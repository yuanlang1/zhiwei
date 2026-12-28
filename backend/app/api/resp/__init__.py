from app.api.resp.service import ServiceResponse


def error_models(*statuses: int) -> dict:
    return {status: {"model": ServiceResponse[None]} for status in statuses}


__all__ = ["ServiceResponse", "error_models"]
