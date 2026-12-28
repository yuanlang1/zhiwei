import logging
import math
from functools import cached_property
from threading import RLock

from openai import APIConnectionError, APIStatusError, OpenAI

from app.config import Settings
from app.error_codes import Code, ServiceError

logger = logging.getLogger(__name__)


class Embeddings:
    dimension = 1024

    def __init__(self, settings: Settings):
        self.settings = settings
        self.lock = RLock()

    @cached_property
    def dense_client(self):
        if not self.settings.embedding_api_key.strip():
            raise ServiceError(
                Code.EMBEDDING_UNAVAILABLE,
                "未配置 EMBEDDING_API_KEY，请在后端设置阿里云百炼 API Key。",
                status=503,
            )
        return OpenAI(
            base_url=self.settings.embedding_base_url,
            api_key=self.settings.embedding_api_key,
            timeout=self.settings.embedding_timeout,
            max_retries=2,
        )

    def dense(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        try:
            with self.lock:
                vectors = []
                for offset in range(0, len(texts), self.settings.embedding_batch_size):
                    batch = texts[offset : offset + self.settings.embedding_batch_size]
                    response = self.dense_client.embeddings.create(
                        model=self.settings.embedding_model, input=batch, encoding_format="float"
                    )
                    ordered = sorted(response.data, key=lambda item: item.index)
                    if [item.index for item in ordered] != list(range(len(batch))):
                        raise ValueError("Incomplete embedding indices")
                    for item in ordered:
                        values = item.embedding
                        if len(values) != self.dimension or not all(
                            isinstance(value, (int, float))
                            and not isinstance(value, bool)
                            and math.isfinite(value)
                            for value in values
                        ):
                            raise ValueError("Invalid embedding values or dimension")
                        norm = math.hypot(*values)
                        if not norm or not math.isfinite(norm):
                            raise ValueError("Invalid embedding norm")
                        vectors.append([value / norm for value in values])
                return vectors
        except ServiceError:
            raise
        except APIStatusError as exc:
            # Provider response bodies can echo input text; log only diagnostic identifiers.
            logger.warning(
                "DashScope embeddings failed: status=%s request_id=%s",
                exc.status_code,
                exc.request_id,
            )
            if exc.status_code in (401, 403):
                message = "阿里云百炼向量接口鉴权失败，请检查密钥和模型权限。"
            elif exc.status_code == 429:
                message = "阿里云百炼向量接口请求受限，请稍后重试。"
            elif exc.status_code in (400, 404, 413, 422):
                message = "阿里云百炼向量请求被拒绝，请检查配置地址、模型名称和输入长度。"
            else:
                message = "阿里云百炼向量服务暂时不可用，请稍后重试。"
            raise ServiceError(Code.EMBEDDING_UNAVAILABLE, message, status=503) from None
        except APIConnectionError:
            logger.warning("DashScope embeddings connection failed or timed out")
            raise ServiceError(
                Code.EMBEDDING_UNAVAILABLE,
                "阿里云百炼向量接口连接失败或超时，请检查网络后重试。",
                status=503,
            ) from None
        except Exception as exc:
            logger.warning("Invalid DashScope embeddings response: %s", type(exc).__name__)
            raise ServiceError(
                Code.EMBEDDING_UNAVAILABLE,
                "阿里云百炼向量响应不完整或格式异常，请稍后重试。",
                status=503,
            ) from None

    def close(self):
        with self.lock:
            client = self.__dict__.get("dense_client")
            if client is not None:
                client.close()
