from flask import Blueprint, render_template, session, redirect, url_for, request, flash, jsonify, current_app
from flask_login import login_user, logout_user, login_required, current_user
from sqlalchemy import func, text
from app.models import Product, User, Order
from app import db
from app.faq import get_answer
import cloudinary.uploader

main = Blueprint('main', __name__)

ADMIN_USERNAME = 'admin'
ADMIN_PASSWORD = 'coachfactory2026'
BTC_ADDRESS = 'bc1qervr0scl6gpzf2sdenquazuw087s6h7f97hfz5'

CATEGORIES = ['Shoulder Bags', 'Totes', 'Crossbody', 'Mini Bags']

# Keep the full photo: pad to a square with the site's background colour
UPLOAD_TRANSFORMATION = [
    {'width': 1000, 'height': 1000, 'crop': 'pad', 'background': 'rgb:f0ede8'}
]


# ─── CART HELPERS ────────────────────────────────────────

def load_cart():
    """Always returns the cart as a dict of {product_id: quantity}."""
    cart = session.get('cart', {})
    if not isinstance(cart, dict):
        cart = {}
        session['cart'] = cart
    return cart


def get_cart_items():
    """Returns a list of {product, quantity, subtotal} for items in the cart."""
    cart = load_cart()
    items = []
    for key, qty in cart.items():
        product = Product.query.get(int(key))
        if product:
            items.append({
                'product': product,
                'quantity': qty,
                'subtotal': product.price * qty,
            })
    return items


# ─── SHIPPING HELPERS ────────────────────────────────────

def calculate_shipping(subtotal):
    """Free shipping for a customer's first order, otherwise free over $200, else $15."""
    if current_user.is_authenticated:
        previous_orders = Order.query.filter_by(user_id=current_user.id).count()
        if previous_orders == 0:
            return 0
    return 0 if subtotal >= 200 else 15


def is_first_order_customer():
    return (current_user.is_authenticated and
            Order.query.filter_by(user_id=current_user.id).count() == 0)


# ─── PUBLIC ROUTES ───────────────────────────────────────

@main.route('/')
def index():
    featured = Product.query.limit(3).all()
    return render_template('index.html', featured=featured)

@main.route('/products')
def products():
    raw_category = request.args.get('category')
    category = (raw_category or '').strip()
    match = next((c for c in CATEGORIES if c.lower() == category.lower()), None)

    current_app.logger.info(
        'PRODUCTS route: raw=%r stripped=%r matched=%r',
        raw_category, category, match
    )

    if not match:
        current_app.logger.warning('PRODUCTS route: no matching category for %r', raw_category)
        return render_template('products.html', products=None,
                               categories=CATEGORIES, active=None)

    items = Product.query.filter(
        func.lower(func.trim(Product.category)) == match.lower()
    ).all()

    current_app.logger.info(
        'PRODUCTS route: found %d product(s) for %r: %s',
        len(items), match, [(p.id, p.name, repr(p.category)) for p in items]
    )

    return render_template('products.html', products=items,
                           categories=CATEGORIES, active=match)

@main.route('/products_debug')
def products_debug():
    raw_category = request.args.get('category')
    category = (raw_category or '').strip()
    match = next((c for c in CATEGORIES if c.lower() == category.lower()), None)

    all_rows = db.session.execute(text(
        "SELECT id, name, '[' || category || ']' AS repr_cat FROM product"
    )).fetchall()

    found = []
    if match:
        found = Product.query.filter(
            func.lower(func.trim(Product.category)) == match.lower()
        ).all()

    return jsonify({
        'raw_category_param': raw_category,
        'stripped': category,
        'matched_category': match,
        'products_found': [{'id': p.id, 'name': p.name, 'category': p.category} for p in found],
        'all_products_with_category_brackets': [[r[0], r[1], r[2]] for r in all_rows],
    })

@main.route('/product/<int:product_id>')
def product_detail(product_id):
    product = Product.query.get_or_404(product_id)
    related = Product.query.filter_by(category=product.category)\
                     .filter(Product.id != product_id).limit(3).all()
    return render_template('product_detail.html', product=product, related=related)

@main.route('/chatbot', methods=['POST'])
def chatbot():
    data = request.get_json(silent=True) or {}
    message = data.get('message', '')
    return jsonify({'reply': get_answer(message)})

@main.route('/add_to_cart/<int:product_id>')
def add_to_cart(product_id):
    if not current_user.is_authenticated:
        flash('Please login to add items to your bag.', 'warning')
        return redirect(url_for('main.login'))
    cart = load_cart()
    key = str(product_id)
    cart[key] = cart.get(key, 0) + 1
    session['cart'] = cart
    flash('Item added to your bag!', 'success')
    return redirect(url_for('main.cart'))

@main.route('/cart')
def cart():
    cart_data = get_cart_items()
    total = sum(item['subtotal'] for item in cart_data)
    shipping = calculate_shipping(total)
    return render_template('cart.html', cart_items=cart_data, total=total,
                           shipping=shipping,
                           is_first_order=is_first_order_customer())

@main.route('/update_quantity/<int:product_id>', methods=['POST'])
def update_quantity(product_id):
    cart = load_cart()
    key = str(product_id)
    try:
        qty = int(request.form.get('quantity', 1))
    except ValueError:
        qty = 1
    if qty < 1:
        cart.pop(key, None)
    else:
        cart[key] = min(qty, 99)
    session['cart'] = cart
    return redirect(request.referrer or url_for('main.cart'))

@main.route('/remove_from_cart/<int:product_id>')
def remove_from_cart(product_id):
    cart = load_cart()
    cart.pop(str(product_id), None)
    session['cart'] = cart
    return redirect(url_for('main.cart'))

# ─── PAYMENT ROUTES ──────────────────────────────────────

@main.route('/payment')
@login_required
def payment():
    cart_data = get_cart_items()
    if not cart_data:
        flash('Your bag is empty.', 'warning')
        return redirect(url_for('main.cart'))
    total = sum(item['subtotal'] for item in cart_data)
    shipping = calculate_shipping(total)
    grand_total = total + shipping
    return render_template('payment.html',
                           cart_items=cart_data,
                           total=total,
                           shipping=shipping,
                           grand_total=grand_total,
                           is_first_order=is_first_order_customer(),
                           btc_address=BTC_ADDRESS)

@main.route('/submit_payment', methods=['POST'])
@login_required
def submit_payment():
    cart_data = get_cart_items()
    if not cart_data:
        return redirect(url_for('main.cart'))

    full_name = request.form.get('full_name', '').strip()
    phone = request.form.get('phone', '').strip()
    address = request.form.get('address', '').strip()
    city = request.form.get('city', '').strip()
    state = request.form.get('state', '').strip()
    zip_code = request.form.get('zip_code', '').strip()
    country = request.form.get('country', '').strip()

    if not all([full_name, phone, address, city, country]):
        flash('Please fill in your name, phone, address, city and country.', 'danger')
        return redirect(url_for('main.payment'))

    total = sum(item['subtotal'] for item in cart_data)
    shipping = calculate_shipping(total)
    grand_total = total + shipping
    tx_hash = request.form.get('tx_hash', '').strip()
    item_names = ','.join(
        f"{item['product'].name} x{item['quantity']}" for item in cart_data
    )

    order = Order(
        user_id=current_user.id,
        total=grand_total,
        status='Pending',
        tx_hash=tx_hash,
        items=item_names,
        full_name=full_name,
        phone=phone,
        address=address,
        city=city,
        state=state,
        zip_code=zip_code,
        country=country,
    )
    db.session.add(order)
    db.session.commit()

    session['cart'] = {}
    session['last_order_id'] = order.id

    return redirect(url_for('main.payment_pending', order_id=order.id))

@main.route('/payment_pending/<int:order_id>')
@login_required
def payment_pending(order_id):
    order = Order.query.get_or_404(order_id)
    return render_template('payment_pending.html', order=order)

@main.route('/receipt/<int:order_id>')
@login_required
def receipt(order_id):
    order = Order.query.get_or_404(order_id)
    return render_template('receipt.html', order=order)

# ─── AUTH ROUTES ─────────────────────────────────────────

@main.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('main.account'))
    if request.method == 'POST':
        first_name = request.form.get('first_name')
        last_name = request.form.get('last_name')
        email = request.form.get('email')
        password = request.form.get('password')
        confirm_password = request.form.get('confirm_password')

        if password != confirm_password:
            flash('Passwords do not match.', 'danger')
            return redirect(url_for('main.register'))

        existing_user = User.query.filter_by(email=email).first()
        if existing_user:
            flash('An account with this email already exists.', 'danger')
            return redirect(url_for('main.register'))

        user = User(first_name=first_name, last_name=last_name, email=email)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        login_user(user)
        flash(f'Welcome to Coach Factory, {first_name}!', 'success')
        return redirect(url_for('main.account'))
    return render_template('register.html')

@main.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('main.account'))
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')
        user = User.query.filter_by(email=email).first()
        if user and user.check_password(password):
            login_user(user)
            flash(f'Welcome back, {user.first_name}!', 'success')
            next_page = request.args.get('next')
            return redirect(next_page or url_for('main.account'))
        else:
            flash('Invalid email or password.', 'danger')
    return render_template('login.html')

@main.route('/logout')
@login_required
def logout():
    logout_user()
    flash('You have been logged out.', 'success')
    return redirect(url_for('main.index'))

@main.route('/account')
@login_required
def account():
    orders = Order.query.filter_by(user_id=current_user.id)\
                  .order_by(Order.created_at.desc()).all()
    return render_template('account.html', orders=orders)

# ─── ADMIN ROUTES ────────────────────────────────────────

@main.route('/admin')
def admin():
    if not session.get('admin_logged_in'):
        return redirect(url_for('main.admin_login'))
    products = Product.query.all()
    users = User.query.all()
    orders = Order.query.order_by(Order.created_at.desc()).all()
    return render_template('admin_dashboard.html',
                           products=products,
                           users=users,
                           orders=orders)

@main.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        if username == ADMIN_USERNAME and password == ADMIN_PASSWORD:
            session['admin_logged_in'] = True
            flash('Welcome back, Admin!', 'success')
            return redirect(url_for('main.admin'))
        else:
            flash('Invalid username or password.', 'danger')
    return render_template('admin_login.html')

@main.route('/admin/logout')
def admin_logout():
    session.pop('admin_logged_in', None)
    flash('Logged out successfully.', 'success')
    return redirect(url_for('main.admin_login'))

@main.route('/admin/confirm_order/<int:order_id>')
def admin_confirm_order(order_id):
    if not session.get('admin_logged_in'):
        return redirect(url_for('main.admin_login'))
    order = Order.query.get_or_404(order_id)
    order.status = 'Confirmed'
    db.session.commit()
    flash(f'Order #{order.id} confirmed successfully!', 'success')
    return redirect(url_for('main.admin'))

@main.route('/admin/reject_order/<int:order_id>')
def admin_reject_order(order_id):
    if not session.get('admin_logged_in'):
        return redirect(url_for('main.admin_login'))
    order = Order.query.get_or_404(order_id)
    order.status = 'Rejected'
    db.session.commit()
    flash(f'Order #{order.id} rejected.', 'danger')
    return redirect(url_for('main.admin'))

@main.route('/admin/add_product', methods=['GET', 'POST'])
def admin_add_product():
    if not session.get('admin_logged_in'):
        return redirect(url_for('main.admin_login'))
    if request.method == 'POST':
        name = request.form.get('name')
        price = float(request.form.get('price'))
        description = request.form.get('description')
        category = request.form.get('category')
        image_urls = []

        files = request.files.getlist('images')
        for file in files:
            if file and file.filename != '':
                upload_result = cloudinary.uploader.upload(
                    file,
                    folder='coach_factory',
                    transformation=UPLOAD_TRANSFORMATION
                )
                image_urls.append(upload_result.get('secure_url', ''))

        product = Product(
            name=name,
            price=price,
            description=description,
            category=category,
            images=','.join(image_urls)
        )
        db.session.add(product)
        db.session.commit()
        flash('Product added successfully!', 'success')
        return redirect(url_for('main.admin'))
    return render_template('admin_add_product.html')

@main.route('/admin/delete_product/<int:product_id>')
def admin_delete_product(product_id):
    if not session.get('admin_logged_in'):
        return redirect(url_for('main.admin_login'))
    product = Product.query.get_or_404(product_id)
    db.session.delete(product)
    db.session.commit()
    flash('Product deleted successfully!', 'success')
    return redirect(url_for('main.admin'))

@main.route('/admin/edit_product/<int:product_id>', methods=['GET', 'POST'])
def admin_edit_product(product_id):
    if not session.get('admin_logged_in'):
        return redirect(url_for('main.admin_login'))
    product = Product.query.get_or_404(product_id)
    if request.method == 'POST':
        product.name = request.form.get('name')
        product.price = float(request.form.get('price'))
        product.description = request.form.get('description')
        product.category = request.form.get('category')

        files = request.files.getlist('images')
        new_urls = []
        for file in files:
            if file and file.filename != '':
                upload_result = cloudinary.uploader.upload(
                    file,
                    folder='coach_factory',
                    transformation=UPLOAD_TRANSFORMATION
                )
                new_urls.append(upload_result.get('secure_url', ''))

        if new_urls:
            existing = product.get_images()
            product.images = ','.join(existing + new_urls)

        db.session.commit()
        flash('Product updated successfully!', 'success')
        return redirect(url_for('main.admin'))
    return render_template('admin_add_product.html', product=product)
