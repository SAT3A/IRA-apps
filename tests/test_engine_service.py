import pytest
from botocore.exceptions import ClientError, EndpointConnectionError, ReadTimeoutError

from app.engine_service import NotebookServiceError, SageMakerEngineService


class FakeClient:
    def __init__(self, status: str = "Stopped") -> None:
        self.status = status
        self.describe_error = None
        self.start_error = None
        self.start_calls = 0

    def describe_notebook_instance(self, *, NotebookInstanceName: str) -> dict:
        assert NotebookInstanceName == "lab-notebook"
        if self.describe_error:
            raise self.describe_error
        return {"NotebookInstanceStatus": self.status, "InstanceType": "ml.t3.medium"}

    def start_notebook_instance(self, *, NotebookInstanceName: str) -> None:
        assert NotebookInstanceName == "lab-notebook"
        self.start_calls += 1
        if self.start_error:
            raise self.start_error


@pytest.fixture()
def service(monkeypatch: pytest.MonkeyPatch) -> tuple[SageMakerEngineService, FakeClient]:
    monkeypatch.setenv("IRA_NOTEBOOK", "lab-notebook")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-southeast-3")
    client = FakeClient()
    service = SageMakerEngineService()
    monkeypatch.setattr(service, "_client", lambda _region: client)
    return service, client


def aws_error(code: str) -> ClientError:
    return ClientError({"Error": {"Code": code, "Message": "sensitive detail"}}, "Test")


def test_stopped_notebook_sends_one_start_request(service) -> None:
    controller, client = service
    state, started = controller.start()
    assert started is True
    assert state["status"] == "StartRequested"
    assert client.start_calls == 1


@pytest.mark.parametrize("state", ["Pending", "InService", "Stopping", "Failed", "Updating"])
def test_non_stopped_state_never_starts(service, state: str) -> None:
    controller, client = service
    client.status = state
    result, started = controller.start()
    assert result["status"] == state
    assert not started
    assert client.start_calls == 0


def test_describe_access_denied_is_safe(service) -> None:
    controller, client = service
    client.describe_error = aws_error("AccessDeniedException")
    with pytest.raises(NotebookServiceError, match="IAM role") as error:
        controller.start()
    assert "sensitive detail" not in str(error.value)
    assert client.start_calls == 0


def test_describe_not_found_and_connection_error(service) -> None:
    controller, client = service
    client.describe_error = aws_error("ValidationException")
    with pytest.raises(NotebookServiceError, match="nama notebook"):
        controller.get_state()
    client.describe_error = EndpointConnectionError(endpoint_url="https://example.invalid")
    with pytest.raises(NotebookServiceError, match="koneksi AWS"):
        controller.get_state()


def test_conflict_after_describe_is_not_reported_as_success(service) -> None:
    controller, client = service
    client.start_error = aws_error("ResourceInUse")
    with pytest.raises(NotebookServiceError, match="Perbarui status"):
        controller.start()
    assert client.start_calls == 1


def test_start_timeout_does_not_retry(service) -> None:
    controller, client = service
    client.start_error = ReadTimeoutError(endpoint_url="https://example.invalid", error="timeout")
    with pytest.raises(NotebookServiceError, match="tidak diketahui"):
        controller.start()
    assert client.start_calls == 1


def test_missing_config_fails_without_client(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("IRA_NOTEBOOK", raising=False)
    monkeypatch.delenv("AWS_DEFAULT_REGION", raising=False)
    service = SageMakerEngineService()
    monkeypatch.setattr(service, "_client", lambda _region: pytest.fail("AWS must not be called"))
    with pytest.raises(NotebookServiceError, match="IRA_NOTEBOOK"):
        service.start()
