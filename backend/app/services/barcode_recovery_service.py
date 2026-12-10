from app.services.barcode_decoder_service import decode_barcode_from_image  # noqa: F401


def recover_barcode_from_image(img):
    return decode_barcode_from_image(img)
