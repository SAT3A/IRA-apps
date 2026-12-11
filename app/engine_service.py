"""Kontrol satu SageMaker Notebook Instance melalui IAM role EC2."""

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.config import get_notebook_config


class NotebookServiceError(Exception):
    """Pesan aman untuk ditampilkan tanpa membocorkan detail AWS."""


class SageMakerEngineService:
    def _configuration(self) -> tuple[str, str]:
        notebook, region = get_notebook_config()
        if not notebook or not region:
            raise NotebookServiceError(
                "Konfigurasi IRA_NOTEBOOK dan AWS_DEFAULT_REGION wajib diisi."
            )
        return notebook, region

    def _client(self, region: str):
        # Jangan otomatis mengulang permintaan start jika hasilnya tidak diketahui.
        return boto3.client(
            "sagemaker",
            region_name=region,
            config=Config(
                connect_timeout=5,
                read_timeout=10,
                retries={"total_max_attempts": 1},
            ),
        )

    @staticmethod
    def _error(exc: Exception, action: str) -> NotebookServiceError:
        if isinstance(exc, ClientError):
            code = exc.response.get("Error", {}).get("Code", "")
            if code in {"AccessDenied", "AccessDeniedException", "UnauthorizedOperation"}:
                return NotebookServiceError("Akses SageMaker ditolak. Periksa IAM role EC2.")
            if action == "start" and code in {"ResourceInUse", "ResourceInUseException"}:
                return NotebookServiceError(
                    "Notebook sedang berubah status. Perbarui status sebelum mencoba lagi."
                )
            if action == "start":
                return NotebookServiceError(
                    "Permintaan start gagal atau hasilnya belum diketahui. "
                    "Perbarui status sebelum mencoba lagi."
                )
            return NotebookServiceError(
                "Permintaan SageMaker ditolak. Periksa nama notebook, region, dan statusnya."
            )
        if action == "start":
            return NotebookServiceError(
                "Hasil permintaan start tidak diketahui. Perbarui status sebelum mencoba lagi."
            )
        return NotebookServiceError(
            "Tidak dapat membaca status SageMaker. Periksa kredensial role dan koneksi AWS."
        )

    def get_state(self) -> dict[str, str]:
        """Describe adalah read-only; status tidak disimpan di memori aplikasi."""
        notebook, region = self._configuration()
        try:
            response = self._client(region).describe_notebook_instance(
                NotebookInstanceName=notebook
            )
        except (BotoCoreError, ClientError) as exc:
            raise self._error(exc, "describe") from exc
        return {
            "notebook_name": notebook,
            "region": region,
            "status": response["NotebookInstanceStatus"],
            "instance_type": response.get("InstanceType", "Unknown"),
        }

    def start(self) -> tuple[dict[str, str], bool]:
        """Mulai hanya jika Stopped; AWS tetap menangani konflik bersamaan."""
        state = self.get_state()
        if state["status"] != "Stopped":
            return state, False

        try:
            self._client(state["region"]).start_notebook_instance(
                NotebookInstanceName=state["notebook_name"]
            )
        except (BotoCoreError, ClientError) as exc:
            raise self._error(exc, "start") from exc

        # API start hanya menerima permintaan, bukan konfirmasi InService.
        return {**state, "status": "StartRequested"}, True


engine_service = SageMakerEngineService()
