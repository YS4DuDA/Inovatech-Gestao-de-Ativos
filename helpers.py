import io
import pandas as pd
from datetime import datetime
from flask import flash 

from PIL import Image 
from pyzbar.pyzbar import decode

def create_excel_report(products):
    data = []
    for p in products:
        data.append({
            'SKU': p.sku,
            'Nome': p.name,
            'Categoria': p.category,
            'Localidade': p.location, 
            'Preço Unitário': p.price,
            'Quantidade Atual': p.qty,
            'Quantidade Mínima': p.min_qty,
            'Alerta Baixo': 'SIM' if p.qty <= p.min_qty else 'NÃO'
        })

    df = pd.DataFrame(data)
    
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        df.to_excel(writer, sheet_name='Inventário', index=False)
    
    output.seek(0)
    return output
def decode_qr_from_image(file_storage):
    try:
        img = Image.open(file_storage.stream)
        decoded = decode(img)
        if not decoded:
            flash('QR não decodificado. Verifique a imagem.', 'danger')
            return None
        text = decoded[0].data.decode('utf-8')
        sku = text.split('|')[0]
        return sku
    except Exception as e:
        flash(f'Erro ao processar a imagem do QR: {e}', 'danger')
        return None