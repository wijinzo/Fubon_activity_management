"""C owns extract_media. Store any API secret on the server, never in the UI."""
from localization import t


def extract_media(file_path, context):
    """Same record contract as A. Descriptions belong to observations, not impact."""
    return {"records": [], "warnings": [t("file.media_saved")]}
