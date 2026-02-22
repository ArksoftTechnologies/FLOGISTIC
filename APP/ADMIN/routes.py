from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify
from flask_login import login_required, current_user
from APP.model import *
from flask_mail import Message
from APP import mail
from sqlalchemy import func, extract
from APP.settings import *
from datetime import datetime

admin_bp = Blueprint('admin_bp', __name__, template_folder='templates', static_folder='static')


# ─────────────────────────────────────────
#  DASHBOARD
# ─────────────────────────────────────────
@admin_bp.route('/dashboard')
@login_required
def dashboard():
    total_customers = User.query.filter_by(role='customer').count()
    total_drivers   = User.query.filter_by(role='driver').count()
    total_orders    = DeliveryOrder.query.count()

    active_orders = DeliveryOrder.query.filter(
        DeliveryOrder.status.in_(['pending', 'assigned', 'in_transit'])
    ).count()

    now = datetime.now()
    members_this_month = User.query.filter_by(role='customer').filter(
        extract('month', User.created_at) == now.month,
        extract('year',  User.created_at) == now.year
    ).count()

    active_drivers   = User.query.filter_by(role='driver', is_active=True).count()
    completed_orders = DeliveryOrder.query.filter_by(status='delivered').count()
    open_tickets     = SupportMessage.query.filter_by(status='open').count()
    in_review_tickets = SupportMessage.query.filter_by(status='in_review').count()

    return render_template(
        'admin/overview.html',
        total_customers=total_customers,
        total_drivers=total_drivers,
        total_orders=total_orders,
        active_orders=active_orders,
        new_customers=members_this_month,
        active_drivers=active_drivers,
        completed_orders=completed_orders,
        open_tickets=open_tickets,
        in_review_tickets=in_review_tickets,
        title=APP_name
    )


# ─────────────────────────────────────────
#  VEHICLE TYPE SETTINGS
# ─────────────────────────────────────────
@admin_bp.route('/settings/vehicle-types', methods=['GET', 'POST'])
@login_required
def vehicle_types_settings():
    if request.method == 'POST':
        name               = request.form.get('name')
        price_per_km       = request.form.get('price_per_km')
        distance_multiplier = request.form.get('distance_multiplier', 1.0)
        vt = VehicleType(
            name=name,
            price_per_km=float(price_per_km),
            distance_multiplier=float(distance_multiplier),
        )
        db.session.add(vt)
        db.session.commit()
        flash('Vehicle type added successfully.', 'success')
        return redirect(url_for('admin_bp.vehicle_types_settings'))

    search_query = request.args.get('q', '')
    page         = request.args.get('page', 1, type=int)
    per_page     = request.args.get('per_page', 9, type=int)
    query        = VehicleType.query
    if search_query:
        query = query.filter(VehicleType.name.ilike(f"%{search_query}%"))
    pagination    = query.paginate(page=page, per_page=per_page, error_out=False)
    vehicle_types = pagination.items

    return render_template(
        'admin/settings.html',
        vehicle_types=vehicle_types,
        pagination=pagination,
        search_query=search_query,
        title=APP_name
    )


@admin_bp.route('/vehicle-types/add', methods=['POST'])
@login_required
def add_vehicle_type():
    name                = request.form.get('name').strip().upper()
    price_per_km        = request.form.get('price_per_km', type=float)
    base_fare           = request.form.get('base_fare', type=float)
    distance_multiplier = request.form.get('distance_multiplier', type=float)
    is_available        = True if request.form.get('is_available') == '1' else False

    if not name or price_per_km is None:
        flash("Vehicle name and price per KM are required.", "danger")
        return redirect(request.referrer)

    if VehicleType.query.filter_by(name=name).first():
        flash(f"{name} already registered.", 'danger')
        return redirect(request.referrer)

    vehicle = VehicleType(
        name=name, price_per_distance=price_per_km,
        base_fare=base_fare, distance_multiplier=distance_multiplier, status=is_available
    )
    db.session.add(vehicle)
    db.session.commit()
    flash(f"Vehicle type '{name}' added successfully.", "success")
    return redirect(request.referrer)


@admin_bp.route('/vehicle-types/edit', methods=['POST'])
@login_required
def edit_vehicle_type():
    vehicle_id          = request.form.get('id', type=int)
    name                = request.form.get('name').strip().upper()
    price_per_km        = request.form.get('price_per_km', type=float)
    base_fare           = request.form.get('base_fare', type=float)
    distance_multiplier = request.form.get('distance_multiplier', type=float)
    is_available        = True if request.form.get('is_available') == '1' else False

    vehicle = VehicleType.query.get(vehicle_id)
    if not vehicle:
        flash("Vehicle type not found.", "danger")
        return redirect(request.referrer)

    vehicle.name                = name
    vehicle.price_per_distance  = price_per_km
    vehicle.base_fare           = base_fare
    vehicle.distance_multiplier = distance_multiplier
    vehicle.status              = is_available
    db.session.commit()
    flash(f"Vehicle type '{name}' updated successfully.", "success")
    return redirect(request.referrer)


@admin_bp.route('/vehicle-types/delete/<int:vehicle_id>', methods=['POST'])
@login_required
def delete_vehicle_type(vehicle_id):
    vehicle = VehicleType.query.get(vehicle_id)
    if not vehicle:
        flash("Vehicle type not found.", "danger")
        return redirect(url_for('admin_bp.vehicle_types_settings'))
    try:
        db.session.delete(vehicle)
        db.session.commit()
        flash(f"Vehicle type '{vehicle.name}' has been deleted.", "success")
    except Exception:
        db.session.rollback()
        flash("Error deleting vehicle type. Please try again.", "danger")
    return redirect(request.referrer)


# ─────────────────────────────────────────
#  CUSTOMERS
# ─────────────────────────────────────────
@admin_bp.route('/customers', methods=['GET'])
@login_required
def customers():
    page         = request.args.get('page', 1, type=int)
    per_page     = request.args.get('per_page', 9, type=int)
    search_query = request.args.get('q', '').strip()
    query        = User.query.filter_by(role='customer')
    if search_query:
        query = query.filter(
            db.or_(User.full_name.ilike(f"%{search_query}%"),
                   User.phone.ilike(f"%{search_query}%"))
        )
    pagination = query.order_by(User.id.desc()).paginate(page=page, per_page=per_page, error_out=False)
    return render_template(
        'admin/customers.html',
        customers=pagination.items,
        pagination=pagination,
        search_query=search_query,
        title=APP_name
    )


@admin_bp.route('/customers/<int:customer_id>')
@login_required
def customer_profile(customer_id):
    customer = User.query.filter_by(id=customer_id, role='customer').first_or_404()

    # Filters
    status_filter  = request.args.get('status', '').strip()
    date_from_str  = request.args.get('date_from', '').strip()
    date_to_str    = request.args.get('date_to', '').strip()
    pay_status     = request.args.get('pay_status', '').strip()
    page           = request.args.get('page', 1, type=int)
    per_page       = 10

    order_query = DeliveryOrder.query.filter_by(customer_id=customer_id)
    if status_filter:
        order_query = order_query.filter(DeliveryOrder.status == status_filter)
    if date_from_str:
        try:
            order_query = order_query.filter(
                DeliveryOrder.created_at >= datetime.strptime(date_from_str, '%Y-%m-%d'))
        except ValueError:
            pass
    if date_to_str:
        try:
            dt = datetime.strptime(date_to_str, '%Y-%m-%d').replace(hour=23, minute=59, second=59)
            order_query = order_query.filter(DeliveryOrder.created_at <= dt)
        except ValueError:
            pass

    order_pagination = order_query.order_by(DeliveryOrder.created_at.desc()).paginate(
        page=page, per_page=per_page, error_out=False)

    # Payments for this customer
    payment_query = Payment.query.filter_by(user_id=customer_id)
    if pay_status:
        payment_query = payment_query.filter(Payment.status == pay_status)
    payments       = payment_query.order_by(Payment.created_at.desc()).all()
    total_paid     = sum(p.amount for p in payments if p.status == 'success')

    return render_template(
        'admin/customer_profile.html',
        customer=customer,
        orders=order_pagination.items,
        order_pagination=order_pagination,
        payments=payments,
        total_paid=total_paid,
        status_filter=status_filter,
        date_from=date_from_str,
        date_to=date_to_str,
        pay_status=pay_status,
        title=APP_name
    )


# ─────────────────────────────────────────
#  DRIVERS
# ─────────────────────────────────────────
@admin_bp.route('/drivers', methods=['GET', 'POST'])
@login_required
def drivers():
    if request.method == 'POST':
        name     = request.form.get('full_name')
        email    = request.form.get('email')
        phone    = request.form.get('phone')
        password = request.form.get('password')

        if not all([name, email, phone, password]):
            flash('All fields are required', 'danger')
            return redirect(url_for('admin_bp.drivers'))

        if User.query.filter((User.email == email) | (User.phone == phone)).first():
            flash('Email or phone number already exists', 'danger')
            return redirect(url_for('admin_bp.drivers'))

        new_driver = User(full_name=name, email=email, phone=phone, role='driver')
        new_driver.set_password(password)
        db.session.add(new_driver)
        db.session.commit()           # commit first so driver gets an ID

        info = {
            'name': name, 'email': email, 'phone': phone, 'password': password,
            'title': APP_name,
            'logo_url': url_for('static', filename='images/jp.png', _external=True)
        }
        try:
            send_riders_account_email(email, info)
            flash('Rider registered successfully! Welcome email sent.', 'success')
        except Exception as e:
            # Don't rollback — account is already created, just warn about email
            flash(f'Rider registered successfully! (Email notification failed: {e})', 'warning')

        return redirect(url_for('admin_bp.drivers'))

    name_filter = request.args.get('name', '', type=str)
    page        = request.args.get('page', 1, type=int)
    query       = User.query.filter_by(role='driver')
    if name_filter:
        query = query.filter(User.full_name.ilike(f"%{name_filter}%"))
    pagination = query.order_by(User.id.desc()).paginate(page=page, per_page=10, error_out=False)

    return render_template(
        'admin/drivers.html',
        drivers=pagination.items,
        pagination=pagination,
        title=APP_name,
        name_filter=name_filter
    )


@admin_bp.route('/drivers/<int:driver_id>')
@login_required
def driver_profile(driver_id):
    driver = User.query.filter_by(id=driver_id, role='driver').first_or_404()

    status_filter = request.args.get('status', '').strip()
    date_from_str = request.args.get('date_from', '').strip()
    date_to_str   = request.args.get('date_to', '').strip()
    page          = request.args.get('page', 1, type=int)
    per_page      = 10

    order_query = DeliveryOrder.query.filter_by(driver_id=driver_id)
    if status_filter:
        order_query = order_query.filter(DeliveryOrder.status == status_filter)
    if date_from_str:
        try:
            order_query = order_query.filter(
                DeliveryOrder.created_at >= datetime.strptime(date_from_str, '%Y-%m-%d'))
        except ValueError:
            pass
    if date_to_str:
        try:
            dt = datetime.strptime(date_to_str, '%Y-%m-%d').replace(hour=23, minute=59, second=59)
            order_query = order_query.filter(DeliveryOrder.created_at <= dt)
        except ValueError:
            pass

    pagination      = order_query.order_by(DeliveryOrder.created_at.desc()).paginate(
        page=page, per_page=per_page, error_out=False)

    total_orders    = DeliveryOrder.query.filter_by(driver_id=driver_id).count()
    delivered_count = DeliveryOrder.query.filter_by(driver_id=driver_id, status='delivered').count()

    return render_template(
        'admin/driver_profile.html',
        driver=driver,
        orders=pagination.items,
        pagination=pagination,
        total_orders=total_orders,
        delivered_count=delivered_count,
        status_filter=status_filter,
        date_from=date_from_str,
        date_to=date_to_str,
        title=APP_name
    )


# ─────────────────────────────────────────
#  ORDERS
# ─────────────────────────────────────────
@admin_bp.route('/orders')
@login_required
def orders():
    ref_filter     = request.args.get('ref', '').strip()
    status_filter  = request.args.get('status', '').strip()
    date_from_str  = request.args.get('date_from', '').strip()
    date_to_str    = request.args.get('date_to', '').strip()
    page           = int(request.args.get('page', 1))
    per_page       = int(request.args.get('per_page', 10))

    query = DeliveryOrder.query.order_by(DeliveryOrder.created_at.desc())

    if ref_filter:
        query = query.filter(DeliveryOrder.ref.ilike(f"%{ref_filter}%"))
    if status_filter:
        query = query.filter(DeliveryOrder.status.ilike(status_filter))

    date_format = "%Y-%m-%d"
    if date_from_str:
        try:
            query = query.filter(DeliveryOrder.created_at >= datetime.strptime(date_from_str, date_format))
        except ValueError:
            pass
    if date_to_str:
        try:
            dt = datetime.strptime(date_to_str, date_format).replace(hour=23, minute=59, second=59)
            query = query.filter(DeliveryOrder.created_at <= dt)
        except ValueError:
            pass

    pagination    = query.paginate(page=page, per_page=per_page, error_out=False)
    all_drivers   = User.query.filter_by(role='driver', is_active=True).all()

    return render_template(
        'admin/orders.html',
        title=APP_name,
        orders=pagination.items,
        pagination=pagination,
        drivers=all_drivers,
        ref_filter=ref_filter,
        status_filter=status_filter,
        date_from=date_from_str,
        date_to=date_to_str
    )


@admin_bp.route('/orders/assign-driver', methods=['POST'])
@login_required
def assign_driver():
    order_id  = request.form.get('order_id')
    driver_id = request.form.get('driver_id')
    order     = DeliveryOrder.query.get_or_404(order_id)
    driver    = User.query.get(driver_id)

    order.driver_id = driver_id
    order.status    = 'assigned'
    db.session.commit()

    # Notify the driver by email
    if driver and driver.email:
        try:
            html_body = render_template(
                'emails/driver_assigned_order.html',
                driver=driver, order=order, APP_name=APP_name,
                logo_url=url_for('static', filename='assets/images/jp.png', _external=True)
            )
            msg = Message(
                subject=f"🚚 {APP_name}: New Order Assigned to You",
                recipients=[driver.email]
            )
            msg.html = html_body
            mail.send(msg)
        except Exception as e:
            print(f"Driver assignment email failed: {e}")

    return jsonify({'success': True})


@admin_bp.route('/orders/change-status', methods=['POST'])
@login_required
def change_status():
    order_id   = request.form.get('order_id')
    new_status = request.form.get('new_status')
    order      = DeliveryOrder.query.get_or_404(order_id)
    order.status = new_status
    db.session.commit()
    return jsonify({'success': True})


@admin_bp.route('/orders/<int:order_id>/delete', methods=['POST'])
@login_required
def delete_order(order_id):
    order = DeliveryOrder.query.get_or_404(order_id)
    db.session.delete(order)
    db.session.commit()
    return jsonify({'success': True})


@admin_bp.route('/orders/<int:order_id>')
@login_required
def order_detail(order_id):
    order       = DeliveryOrder.query.get_or_404(order_id)
    all_drivers = User.query.filter_by(role='driver', is_active=True).all()
    return render_template('admin/order_detail.html', order=order, drivers=all_drivers, title=APP_name)


# ─────────────────────────────────────────
#  PAYMENTS
# ─────────────────────────────────────────
@admin_bp.route('/payments')
@login_required
def payments():
    status_filter = request.args.get('status', '').strip()
    date_from_str = request.args.get('date_from', '').strip()
    date_to_str   = request.args.get('date_to', '').strip()
    page          = request.args.get('page', 1, type=int)
    per_page      = 15

    query = Payment.query.order_by(Payment.created_at.desc())

    if status_filter:
        query = query.filter(Payment.status == status_filter)
    if date_from_str:
        try:
            query = query.filter(Payment.created_at >= datetime.strptime(date_from_str, '%Y-%m-%d'))
        except ValueError:
            pass
    if date_to_str:
        try:
            dt = datetime.strptime(date_to_str, '%Y-%m-%d').replace(hour=23, minute=59, second=59)
            query = query.filter(Payment.created_at <= dt)
        except ValueError:
            pass

    pagination  = query.paginate(page=page, per_page=per_page, error_out=False)

    # Total of FILTERED query (all pages) — for accounting accuracy
    total_query = Payment.query
    if status_filter:
        total_query = total_query.filter(Payment.status == status_filter)
    if date_from_str:
        try:
            total_query = total_query.filter(Payment.created_at >= datetime.strptime(date_from_str, '%Y-%m-%d'))
        except ValueError:
            pass
    if date_to_str:
        try:
            dt = datetime.strptime(date_to_str, '%Y-%m-%d').replace(hour=23, minute=59, second=59)
            total_query = total_query.filter(Payment.created_at <= dt)
        except ValueError:
            pass
    total_amount = db.session.query(func.sum(Payment.amount)).filter(
        Payment.status == 'success'
    )
    if status_filter:
        total_amount = total_amount.filter(Payment.status == status_filter)
    if date_from_str:
        try:
            total_amount = total_amount.filter(Payment.created_at >= datetime.strptime(date_from_str, '%Y-%m-%d'))
        except ValueError:
            pass
    if date_to_str:
        try:
            dt = datetime.strptime(date_to_str, '%Y-%m-%d').replace(hour=23, minute=59, second=59)
            total_amount = total_amount.filter(Payment.created_at <= dt)
        except ValueError:
            pass
    total_received = total_amount.scalar() or 0.0

    return render_template(
        'admin/payments.html',
        payments=pagination.items,
        pagination=pagination,
        total_received=total_received,
        status_filter=status_filter,
        date_from=date_from_str,
        date_to=date_to_str,
        title=APP_name
    )


# ─────────────────────────────────────────
#  REPORTS
# ─────────────────────────────────────────
@admin_bp.route('/reports')
@login_required
def reports():
    # Key stats
    total_orders    = DeliveryOrder.query.count()
    delivered       = DeliveryOrder.query.filter_by(status='delivered').count()
    pending         = DeliveryOrder.query.filter_by(status='pending').count()
    in_transit      = DeliveryOrder.query.filter(
        DeliveryOrder.status.in_(['assigned', 'picked_up', 'in_transit'])).count()
    cancelled       = DeliveryOrder.query.filter_by(status='cancelled').count()

    total_customers = User.query.filter_by(role='customer').count()
    total_drivers   = User.query.filter_by(role='driver').count()

    total_revenue   = db.session.query(func.sum(Payment.amount)).filter_by(status='success').scalar() or 0
    total_payments  = Payment.query.filter_by(status='success').count()
    pending_payments= Payment.query.filter_by(status='pending').count()

    # Monthly order counts (current year)
    now = datetime.now()

    monthly_orders = db.session.query(
        extract('month', DeliveryOrder.created_at).label('month'),
        func.count(DeliveryOrder.id).label('count')
    ).filter(extract('year', DeliveryOrder.created_at) == now.year).group_by('month').all()

    orders_by_month = [0] * 12
    for month, count in monthly_orders:
        orders_by_month[int(month) - 1] = count

    monthly_revenue = db.session.query(
        extract('month', Payment.created_at).label('month'),
        func.sum(Payment.amount).label('total')
    ).filter(
        Payment.status == 'success',
        extract('year', Payment.created_at) == now.year
    ).group_by('month').all()

    revenue_by_month = [0.0] * 12
    for month, total in monthly_revenue:
        revenue_by_month[int(month) - 1] = float(total or 0)

    # Top 5 drivers by deliveries
    top_drivers = db.session.query(
        User.full_name,
        func.count(DeliveryOrder.id).label('deliveries')
    ).join(DeliveryOrder, User.id == DeliveryOrder.driver_id) \
     .filter(DeliveryOrder.status == 'delivered') \
     .group_by(User.id) \
     .order_by(func.count(DeliveryOrder.id).desc()) \
     .limit(5).all()

    return render_template(
        'admin/reports.html',
        total_orders=total_orders,
        delivered=delivered,
        pending=pending,
        in_transit=in_transit,
        cancelled=cancelled,
        total_customers=total_customers,
        total_drivers=total_drivers,
        total_revenue=total_revenue,
        total_payments=total_payments,
        pending_payments=pending_payments,
        orders_by_month=orders_by_month,
        revenue_by_month=revenue_by_month,
        top_drivers=top_drivers,
        current_year=now.year,
        title=APP_name
    )


# ─────────────────────────────────────────
#  ADMIN PROFILE
# ─────────────────────────────────────────
@admin_bp.route('/profile', methods=['GET'])
@login_required
def profile():
    return render_template('admin/profile.html', title=APP_name)


@admin_bp.route('/profile/change-password', methods=['POST'])
@login_required
def change_password():
    old_password = request.form.get('old_password', '')
    new_password = request.form.get('new_password', '')
    confirm      = request.form.get('confirm_password', '')

    if not old_password or not new_password or not confirm:
        flash('All password fields are required.', 'danger')
        return redirect(url_for('admin_bp.profile'))

    if not current_user.check_password(old_password):
        flash('Current password is incorrect.', 'danger')
        return redirect(url_for('admin_bp.profile'))

    if new_password != confirm:
        flash('New passwords do not match.', 'danger')
        return redirect(url_for('admin_bp.profile'))

    current_user.set_password(new_password)
    db.session.commit()
    flash('Password changed successfully!', 'success')
    return redirect(url_for('admin_bp.profile'))


@admin_bp.route('/profile/update', methods=['POST'])
@login_required
def update_profile():
    full_name = request.form.get('full_name', '').strip()
    email     = request.form.get('email', '').strip()
    phone     = request.form.get('phone', '').strip()
    address   = request.form.get('address', '').strip()

    if full_name:
        current_user.full_name = full_name
    if email:
        current_user.email = email
    if phone:
        current_user.phone = phone
    if address:
        current_user.address = address

    db.session.commit()
    flash('Profile updated successfully!', 'success')
    return redirect(url_for('admin_bp.profile'))


# ─────────────────────────────────────────
#  SUPPORT MESSAGES
# ─────────────────────────────────────────
@admin_bp.route('/support')
@login_required
def support_messages():
    status_filter = request.args.get('status', '').strip()
    date_from_str = request.args.get('date_from', '').strip()
    date_to_str   = request.args.get('date_to', '').strip()
    search        = request.args.get('q', '').strip()
    page          = request.args.get('page', 1, type=int)
    per_page      = 15

    query = SupportMessage.query.order_by(SupportMessage.created_at.desc())

    if status_filter:
        query = query.filter(SupportMessage.status == status_filter)
    if date_from_str:
        try:
            query = query.filter(SupportMessage.created_at >= datetime.strptime(date_from_str, '%Y-%m-%d'))
        except ValueError:
            pass
    if date_to_str:
        try:
            dt = datetime.strptime(date_to_str, '%Y-%m-%d').replace(hour=23, minute=59, second=59)
            query = query.filter(SupportMessage.created_at <= dt)
        except ValueError:
            pass
    if search:
        query = query.filter(
            db.or_(
                SupportMessage.customer_name.ilike(f"%{search}%"),
                SupportMessage.subject.ilike(f"%{search}%"),
                SupportMessage.customer_email.ilike(f"%{search}%"),
            )
        )

    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    open_count = SupportMessage.query.filter_by(status='open').count()

    return render_template(
        'admin/support.html',
        messages=pagination.items,
        pagination=pagination,
        open_count=open_count,
        status_filter=status_filter,
        date_from=date_from_str,
        date_to=date_to_str,
        search=search,
        title=APP_name
    )


@admin_bp.route('/support/<int:msg_id>/update-status', methods=['POST'])
@login_required
def update_support_status(msg_id):
    msg        = SupportMessage.query.get_or_404(msg_id)
    new_status = request.form.get('status', 'open')
    msg.status = new_status
    msg.updated_at = datetime.utcnow()
    db.session.commit()
    flash(f'Support ticket #{msg_id} marked as {new_status}.', 'success')
    return redirect(url_for('admin_bp.support_messages'))


# ─────────────────────────────────────────
#  CHART DATA ENDPOINTS
# ─────────────────────────────────────────
@admin_bp.route("/order-flow", methods=["GET"])
def get_order_flow():
    year = request.args.get("year", type=int, default=datetime.now().year)
    monthly_counts = (
        db.session.query(
            extract("month", DeliveryOrder.created_at).label("month"),
            func.count(DeliveryOrder.id).label("count")
        )
        .filter(extract("year", DeliveryOrder.created_at) == year)
        .group_by("month").order_by("month").all()
    )
    orders_per_month = {m: 0 for m in range(1, 13)}
    for month, count in monthly_counts:
        orders_per_month[int(month)] = count
    return jsonify({"year": year, "data": [orders_per_month[m] for m in range(1, 13)]})


@admin_bp.route('/customers-inflow/<int:year>')
@login_required
def customers_inflow(year):
    monthly_counts = [0] * 12
    results = db.session.query(
        extract('month', User.created_at).label('month'),
        db.func.count(User.id)
    ).filter(
        User.role == 'customer',
        extract('year', User.created_at) == year
    ).group_by('month').all()
    for month, count in results:
        monthly_counts[int(month) - 1] = count
    return jsonify({"year": year, "monthly_counts": monthly_counts})


# ─────────────────────────────────────────
#  HELPER: EMAIL FUNCTIONS
# ─────────────────────────────────────────
def send_riders_account_email(email, info):
    html_content = render_template('emails/send_riders_account_email.html', info=info, title=APP_name)
    msg = Message(f'{APP_name}: RIDERS ACCOUNT', recipients=[email])
    msg.html = html_content
    mail.send(msg)