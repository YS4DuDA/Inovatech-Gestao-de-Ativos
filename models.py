from flask_sqlalchemy import SQLAlchemy
from datetime import datetime

db = SQLAlchemy()

class Product(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    sku = db.Column(db.String(50), unique=True, nullable=False)
    
    name = db.Column(db.String(100), nullable=False)
    category = db.Column(db.String(100))
    location = db.Column(db.String(100)) 
    price = db.Column(db.Float, default=0.0) 
    
    qty = db.Column(db.Integer, default=0)
    min_qty = db.Column(db.Integer, default=1)
    

    movements = db.relationship('Movement', backref='product', lazy=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Movement(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    product_sku = db.Column(db.String(50), db.ForeignKey('product.sku'), nullable=False)
    change = db.Column(db.Integer, nullable=False) 
    note = db.Column(db.String(255))
    ts = db.Column(db.DateTime, default=datetime.utcnow)
    

class KanbanTask(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    product_sku = db.Column(db.String(50), db.ForeignKey('product.sku'), nullable=False)
    # Status: 'A_FAZER', 'EM_PROCESSO', 'AGUARDANDO_RECEBIMENTO', 'CONCLUIDO'
    status = db.Column(db.String(50), default='A_FAZER', nullable=False)
    date_created = db.Column(db.DateTime, default=datetime.utcnow)


    product = db.relationship('Product', backref='kanban_tasks')