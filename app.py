from flask import Flask, render_template, request, redirect, url_for, send_file, flash
from sqlalchemy import func
import os
import io
import qrcode
from datetime import datetime
import pytz 

try:
    from PIL import Image
    from pyzbar.pyzbar import decode
except ImportError:
    def decode_qr_from_image(file_storage):
        flash('ERRO: Bibliotecas de leitura de QR não encontradas (pillow/pyzbar). Instalação falhou.', 'danger')
        return None
# ------------------------------------------------------------------

# IMPORTAÇÕES ESSENCIAIS
from models import db, Product, Movement, KanbanTask 
from helpers import create_excel_report, decode_qr_from_image

# --- VARIÁVEIS DE CONFIGURAÇÃO E SEGURANÇA ---
MANAGER_PASSWORD = "gerente123" 
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# --- INICIALIZAÇÃO DO APP ---
app = Flask(__name__)
app.config['SECRET_KEY'] = 'troque_para_uma_chave_secreta'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + os.path.join(BASE_DIR, 'inventory.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db.init_app(app)

with app.app_context():
    QR_FOLDER = os.path.join(BASE_DIR, 'static', 'qr')
    os.makedirs(QR_FOLDER, exist_ok=True)
    db.create_all() 
    print("--- BANCO DE DADOS CRIADO/VERIFICADO ---")
# --- Rotas Principais ---
@app.route('/')
def index():
    """Rota Raiz: Carrega o Dashboard com KPIs."""

    total = Product.query.count()
    low_count = Product.query.filter(Product.qty <= Product.min_qty).count()
    recent_mov = Movement.query.order_by(Movement.ts.desc()).limit(10).all()
    
    active_statuses = ['A_FAZER', 'EM_PROCESSO', 'AGUARDANDO_RECEBIMENTO']
    
    tasks_a_fazer = KanbanTask.query.filter_by(status='A_FAZER').count()
    tasks_em_processo = KanbanTask.query.filter_by(status='EM_PROCESSO').count()
    tasks_aguardando = KanbanTask.query.filter_by(status='AGUARDANDO_RECEBIMENTO').count()
    

    total_active_tasks = KanbanTask.query.filter(
        KanbanTask.status.in_(active_statuses)
    ).count()

    return render_template('index.html', 
        total=total, 
        low_count=low_count, 
        recent_mov=recent_mov,
        tasks_a_fazer=tasks_a_fazer,       
        tasks_em_processo=tasks_em_processo, 
        tasks_aguardando=tasks_aguardando,
        total_active_tasks=total_active_tasks 
    )

@app.route('/products')
def inventory():
    q = request.args.get('q')
    if q:
        products = Product.query.filter(
            (Product.name.like(f'%{q}%')) | (Product.sku.like(f'%{q}%'))
        ).all()
    else:
        products = Product.query.order_by(Product.name).all()
    return render_template('inventory.html', products=products, q=q)

@app.route('/add_product', methods=['GET', 'POST'])
def add_product():
    if request.method == 'POST':
        sku = request.form['sku'].strip().upper()
        name = request.form['name'].strip()
        category = request.form.get('category','').strip()
        qty = int(request.form.get('qty',0))
        min_qty = int(request.form.get('min_qty',1))
        
        location = request.form['location'].strip()
        price = float(request.form.get('price', 0.0))
        
        if not sku or not name:
            flash('SKU e Nome são obrigatórios.', 'danger')
            return redirect(url_for('add_product'))

        if Product.query.filter_by(sku=sku).first():
            flash('SKU já existe. Use um código único.', 'warning')
            return redirect(url_for('add_product'))

        new_product = Product(
            sku=sku, name=name, category=category, qty=qty, 
            min_qty=min_qty
        )
        new_product.location = location
        new_product.price = price
        
        db.session.add(new_product)
        
        if qty > 0:
            tz = pytz.timezone('America/Sao_Paulo')
            local_now = datetime.now(tz) 
            
            initial_movement = Movement(
                product_sku=sku, change=qty, 
                note='Estoque inicial de cadastro', 
                ts=local_now
            )
            db.session.add(initial_movement)
            
        db.session.commit()
        
        if new_product.qty <= new_product.min_qty:
            active_statuses = ['A_FAZER', 'EM_PROCESSO', 'AGUARDANDO_RECEBIMENTO']
            active_task = KanbanTask.query.filter_by(product_sku=sku).filter(
                KanbanTask.status.in_(active_statuses)
            ).first()
            
            if not active_task:
                 task_title = f'PICKING: Repor {new_product.name}'
                 task = KanbanTask(product_sku=sku, status='A_FAZER')
                 task.title = task_title
                 db.session.add(task)
                 db.session.commit()
                 flash('Atenção: Estoque baixo detectado. Tarefa Kanban criada!', 'warning')


        flash(f'Produto {name} ({sku}) cadastrado com sucesso e QR gerado!', 'success')
        return redirect(url_for('inventory'))
        
    return render_template('add_product.html')

@app.route('/product/<sku>')
def product_detail(sku):
    p = Product.query.filter_by(sku=sku).first_or_404()
    movements = Movement.query.filter_by(product_sku=sku).order_by(Movement.ts.desc()).all()
    qr_path = url_for('download_qr', sku=p.sku)
    return render_template('product_detail.html', p=p, movements=movements, qr_path=qr_path)

@app.route('/movement', methods=['POST'])
def movement():
    sku = request.form['sku'].upper().strip()
    change = int(request.form['change'])
    note = request.form['note'].strip()
    
    product = Product.query.filter_by(sku=sku).first()
    if not product:
        flash(f'SKU {sku} não encontrado.', 'danger')
        return redirect(url_for('index'))
    
    if product.qty + change < 0:
        flash(f'Falha: Estoque ficaria negativo ({product.qty} + {change} = {product.qty + change}).', 'danger')
        return redirect(url_for('product_detail', sku=sku))

    product.qty += change
    
    tz = pytz.timezone('America/Sao_Paulo')
    local_now = datetime.now(tz) 
    
    new_movement = Movement(
        product_sku=sku, change=change, 
        note=note if note else ('Entrada manual' if change > 0 else 'Saída manual'),
        ts=local_now 
    )
    db.session.add(new_movement)
    db.session.commit()
    
    if product.qty <= product.min_qty and change < 0:
        active_statuses = ['A_FAZER', 'EM_PROCESSO', 'AGUARDANDO_RECEBIMENTO']
        
        active_task = KanbanTask.query.filter_by(product_sku=sku).filter(
            KanbanTask.status.in_(active_statuses)
        ).first()
        
        if not active_task:
             task_title = f'PICKING: Repor {product.name}'
             task = KanbanTask(product_sku=sku, status='A_FAZER')
             task.title = task_title
             db.session.add(task)
             db.session.commit()
             flash('Atenção: Saída registrada. Estoque baixo detectado e Tarefa Kanban criada!', 'warning')


    flash(f'Movimentação de {change} unidades para {product.name} registrada. Estoque atual: {product.qty}', 'success')
    return redirect(url_for('product_detail', sku=sku))

@app.route('/product/<sku>/delete', methods=['POST'])
def delete_product(sku):
    password = request.form.get('manager_password')
    
    if password != MANAGER_PASSWORD:
        flash('A Senha de Gerente está incorreta. Exclusão não permitida.', 'danger')
        return redirect(url_for('inventory'))

    product = Product.query.filter_by(sku=sku).first_or_404()
    
    Movement.query.filter_by(product_sku=sku).delete()
    KanbanTask.query.filter_by(product_sku=sku).delete()
    
    db.session.delete(product)
    db.session.commit()
    
    try:
        os.remove(os.path.join(app.root_path, 'static', 'qr', f'{sku}.png'))
    except FileNotFoundError:
        pass 
        
    flash(f'Produto {sku} e todos os registros associados foram EXCLUÍDOS com sucesso.', 'success')
    return redirect(url_for('inventory'))


@app.route('/download_qr/<sku>')
def download_qr(sku):
    qr = qrcode.QRCode(version=1, box_size=5, border=2)
    qr.add_data(sku)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")

    img_io = io.BytesIO()
    img.save(img_io, 'PNG')
    img_io.seek(0)
    
    return send_file(
        img_io,
        mimetype='image/png',
        as_attachment=True,
        download_name=f'QR_{sku}.png'
    )

@app.route('/scan_qr', methods=['GET', 'POST'])
def scan_qr():
    if request.method == 'POST':
        if 'qrfile' not in request.files:
            flash('Nenhum arquivo enviado.', 'danger')
            return redirect(url_for('scan_qr'))
        
        file = request.files['qrfile']
        if file.filename == '':
            flash('Nenhum arquivo selecionado.', 'danger')
            return redirect(url_for('scan_qr'))
        
        if file:
            sku = decode_qr_from_image(file)
            
            if not sku:
                return redirect(url_for('scan_qr'))
            
            action = request.form['action'] 
            amount = int(request.form['amount'])
            
            change = amount if action == 'in' else -amount
            note = f'Movimentação via QR (Ação: {action.upper()})'

            product = Product.query.filter_by(sku=sku).first()
            if not product:
                flash(f'SKU {sku} lido, mas não encontrado no banco de dados.', 'danger')
                return redirect(url_for('scan_qr'))
            
            if product.qty + change < 0:
                flash(f'Falha na leitura do QR: Estoque ficaria negativo para {product.name}.', 'danger')
                return redirect(url_for('product_detail', sku=sku))

            product.qty += change
            new_movement = Movement(product_sku=sku, change=change, note=note)
            db.session.add(new_movement)
            db.session.commit()

            flash(f'QR lido com sucesso! {product.name} ({sku}) foi atualizado em {change} unidades. Estoque atual: {product.qty}', 'success')
            return redirect(url_for('product_detail', sku=sku))
                
    return render_template('scan_qr.html')

@app.route('/picking')
def picking_order():
    """
    Gera a lista de picking (ordens de reposição) dos itens com estoque abaixo
    do mínimo, ordenada pela localização para otimizar o roteiro.
    """
    from datetime import datetime

    items_for_picking = Product.query.filter(Product.qty < Product.min_qty).all()

    sorted_for_route = sorted(
        items_for_picking, 
        key=lambda p: p.location if p.location else 'ZZZ'
    )
    order_id = f"OS-{datetime.now().strftime('%Y%m%d')}-{len(sorted_for_route):03d}"
    
    return render_template('picking_list.html', 
                           items=sorted_for_route, 
                           order_id=order_id)


@app.route('/confirm_pick', methods=['POST'])
def confirm_pick():
    sku = request.form.get('sku')
    qty_to_pick = int(request.form.get('qty_to_pick', 0))
    
    if qty_to_pick <= 0:
        flash("A quantidade a ser coletada deve ser maior que zero.", 'danger')
        return redirect(url_for('picking_order')) 

    product = Product.query.filter_by(sku=sku).first()
    
    if not product or product.qty < qty_to_pick:
        flash(f"Falha na Coleta: Estoque insuficiente para o SKU {sku}.", 'danger')
        return redirect(url_for('picking_order'))

    tz = pytz.timezone('America/Sao_Paulo')
    local_now = datetime.now(tz)
    
    change = -qty_to_pick 
    
    new_movement = Movement(
        product_sku=sku, change=change, 
        note=f'Picking - {qty_to_pick} un. enviadas para Produção', 
        ts=local_now
    )
    db.session.add(new_movement)
    product.qty += change 
    db.session.commit()
    flash(f"Coleta de {qty_to_pick} unidades de {product.name} (SKU: {sku}) confirmada e enviada à Produção.", 'success')
    return redirect(url_for('picking_order'))


# --- ROTAS KANBAN, ABC e EXPORTAÇÃO ---

@app.route('/kanban')
def kanban():
    statuses = ['A_FAZER', 'EM_PROCESSO', 'AGUARDANDO_RECEBIMENTO', 'CONCLUIDO']
    
    tasks_by_status = {status: [] for status in statuses}
    all_tasks = KanbanTask.query.all() 

    for task in all_tasks:
        product = Product.query.filter_by(sku=task.product_sku).first()
        if product:
            task.product = product
            if task.status in tasks_by_status:
                tasks_by_status[task.status].append(task)
            
    status_names = {
        'A_FAZER': '1. Picking: A Fazer',
        'EM_PROCESSO': '2. Pedido de Compra',
        'AGUARDANDO_RECEBIMENTO': '3. Aguardando Recebimento',
        'CONCLUIDO': '4. Concluído'
    }

    return render_template('kanban.html', tasks_by_status=tasks_by_status, status_names=status_names, statuses=statuses)

@app.route('/update_kanban/<int:task_id>/<new_status>', methods=['POST'])
def update_kanban(task_id, new_status):
    task = KanbanTask.query.get_or_404(task_id)
    
    task.status = new_status
    db.session.commit()
    flash(f"Tarefa {task_id} movida para {new_status}.", 'success')
    return redirect(url_for('kanban'))

@app.route('/delete_kanban_task/<int:task_id>', methods=['POST'])
def delete_kanban_task(task_id):
    task = KanbanTask.query.get_or_404(task_id)
    db.session.delete(task)
    db.session.commit()
    flash('Tarefa excluída com sucesso.', 'success')
    return redirect(url_for('kanban'))

@app.route('/abc_report')
def abc_report():
    products = Product.query.all()
    
    products_for_abc = []
    
    for p in products:
        try:
            p.total_value = p.qty * p.price 
            p.location
            products_for_abc.append(p)
        except AttributeError:
            continue
            
    grand_total_value = sum(p.total_value for p in products_for_abc)
    
    if grand_total_value == 0:
        return render_template('abc_report.html', products=[], grand_total_value=0)

    cumulative_percentage = 0
    sorted_products = sorted(products_for_abc, key=lambda p: p.total_value, reverse=True)
    
    for p in sorted_products:
        p.value_percentage = (p.total_value / grand_total_value) * 100
        
        cumulative_percentage += p.value_percentage
        p.cumulative_percentage = cumulative_percentage
        
        if p.cumulative_percentage <= 80:
            p.abc_class = 'A'
        elif p.cumulative_percentage <= 95:
            p.abc_class = 'B'
        else:
            p.abc_class = 'C'

    return render_template('abc_report.html', products=sorted_products, grand_total_value=grand_total_value)


@app.route('/export')
def export():
    products = Product.query.order_by(Product.name).all()
    excel_file = create_excel_report(products)
    return send_file(excel_file, download_name='inventory.xlsx', as_attachment=True)


if __name__ == '__main__':
    app.run(debug=True, host='127.0.0.1', port=5000)