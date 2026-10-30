import qrcode

def make_qr(data, output_path):
    img = qrcode.QRCode(version=None, box_size=10, border=4,
                        error_correction=qrcode.constants.ERROR_CORRECT_M)
    img.add_data(data)
    img.make(fit=True)
    img.make_image(fill_color="black", back_color="white").save(output_path)
    return output_path
