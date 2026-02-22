import requests
from flask import Blueprint, request, jsonify, render_template, url_for, current_app
from flask_jwt_extended import jwt_required, create_access_token, get_jwt_identity
from flask_mail import Message
from APP.model import *
from datetime import datetime
from APP import *
from APP.settings import *
from sqlalchemy.orm import load_only
from math import radians, cos, sin, asin, sqrt
from sqlalchemy import func
import random
import string


api_bp = Blueprint('api_bp', __name__, template_folder='templates', static_folder='static')

BASE_PRICE = 1000  # Base fare
PRICE_PER_KG = 500  # â‚¦ per kg
PRICE_PER_KM = 200  # â‚¦ per km

PAYSTACK_KEY = 'sk_test_e8b3e0fc5a7add87ccb7d22578def40ac691715f'

# ---------------------- AUTH ----------------------
@api_bp.route('/register', methods=['POST'])
def register():
    try:
        data = request.get_json() or {}

        # Extract fields
        full_name = data.get('full_name')
        email = data.get('email')
        phone = data.get('phone')
        password = data.get('password')
        address = data.get('address')
        role = data.get('role', 'customer')

        # Validate required fields
        if not all([full_name, email, phone, password]):
            return jsonify({'error': 'Missing required fields (full_name, email, phone, password)'}), 400

        # Check duplicates
        if User.query.filter_by(phone=phone).first():
            return jsonify({'error': 'Phone already registered'}), 400
        if User.query.filter_by(email=email).first():
            return jsonify({'error': 'Email already registered'}), 400

        # Create user
        user = User(
            full_name=full_name.strip(),
            phone=phone.strip(),
            email=email.strip().lower(),
            address=address.strip() if address else None,
            role=role
        )
        user.set_password(password)

        db.session.add(user)
        db.session.commit()

        return jsonify({
            'message': 'User registered successfully',
            'user': {
                'id': user.id,
                'full_name': user.full_name,
                'email': user.email,
                'phone': user.phone,
                'role': user.role
            }
        }), 201

    except KeyError as e:
        db.session.rollback()
        return jsonify({'error': f'Missing required field: {str(e)}'}), 400

    except Exception as e:
        db.session.rollback()
        return jsonify({
            'error': 'Registration failed',
            'details': str(e)
        }), 500



@api_bp.route('/login', methods=['POST'])
def login():
    try:
        data = request.get_json() or {}

        phone = data.get('phone')
        password = data.get('password')

        # Validate required fields
        if not phone or not password:
            return jsonify({'error': 'Phone and password are required'}), 400

        # Look up user
        user = User.query.filter_by(phone=phone.strip()).first()

        if not user or not user.check_password(password):
            return jsonify({'error': 'Invalid credentials'}), 401

        # Create token
        access_token = create_access_token(identity=str(user.id))

        return jsonify({
            'message': 'Login successful',
            'access_token': access_token,
            'user': user.obj_to_dict()
        }), 200

    except Exception as e:
        db.session.rollback()   # Safe rollback if anything was in progress
        return jsonify({
            'error': 'Login failed',
            'details': str(e)
        }), 500


@api_bp.route('/vehicle-types', methods=['GET'])
@jwt_required(optional=True)   # optional if you want guests to see it, remove if auth required
def get_vehicle_types():
    try:
        # Only fetch available vehicle types
        vehicles = VehicleType.query.filter_by(status=True).all()

        # Convert each vehicle to a dict using the obj_to_dict method
        vehicle_list = [v.obj_to_dict() for v in vehicles]

        return jsonify({
            "message": "Available vehicle types fetched successfully",
            "count": len(vehicle_list),
            "data": vehicle_list
        }), 200

    except Exception as e:
        return jsonify({"error": "Failed to fetch vehicle types", "details": str(e)}), 500

def haversine(lat1, lon1, lat2, lon2):
    # Calculate the great circle distance in kilometers
    R = 6371  # Earth radius in km
    dlat = radians(lat2 - lat1)
    dlon = radians(lon2 - lon1)
    a = sin(dlat/2)**2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon/2)**2
    c = 2 * asin(sqrt(a))
    return R * c

@api_bp.route('/calculate-delivery-cost', methods=['POST'])
@jwt_required()
def calculate_delivery_cost():
    data = request.get_json()

    pickup_coords = data.get('pickup_coordinates')
    delivery_coords = data.get('delivery_coordinates')
    vehicle_type = data.get('vehicle_type')

    if not (pickup_coords and delivery_coords and vehicle_type):
        return jsonify({'error': 'Missing required data'}), 400

    vehicle = VehicleType.query.filter_by(id=int(vehicle_type), status=True).first()
    if not vehicle:
        return jsonify({'error': 'Vehicle type not found or unavailable'}), 404

    try:
        straight_distance = haversine(
            float(pickup_coords['lat']), float(pickup_coords['lng']),
            float(delivery_coords['lat']), float(delivery_coords['lng'])
        )
    except (KeyError, TypeError, ValueError):
        return jsonify({'error': 'Invalid coordinates'}), 400

    adjusted_distance = straight_distance * vehicle.distance_multiplier
    raw_cost = adjusted_distance * vehicle.price_per_distance
    final_cost = max(raw_cost, vehicle.base_fare)

    breakdown = {
        'straight_line_km': round(straight_distance, 2),
        'multiplier': vehicle.distance_multiplier,
        'adjusted_distance_km': round(adjusted_distance, 2),
        'vehicle_price_per_km': vehicle.price_per_distance,
        'vehicle_type': vehicle.name,
        'raw_cost': round(raw_cost, 2),
        'base_fare': vehicle.base_fare,
        'minimum_cost_applied': raw_cost < vehicle.base_fare,
        'final_cost': round(final_cost, 2)
    }

    return jsonify({
        'message': 'Cost calculated',
        'request_data': data,
        'breakdown': breakdown
    }), 200


@api_bp.route('/orders', methods=['POST'])
@jwt_required()
def create_order():
    user_id = get_jwt_identity()
    data = request.get_json()

    try:
        # Extract required fields
        pickup_address = data['pickup_address']
        delivery_address = data['delivery_address']
        receiver_name = data['receiver_name']
        receiver_phone = data['receiver_phone']
        vehicle_type_id = data['vehicle_type_id']
        who_will_pay = data.get('who_will_pay')

        # Coordinates (optional but highly recommended)
        pickup_coords = data.get('pickup_coordinates', {})
        delivery_coords = data.get('delivery_coordinates', {})

        # Cost breakdown (from /calculate-delivery-cost)
        breakdown = data.get('breakdown', {})

        order = DeliveryOrder(
            customer_id=user_id,
            pickup_address=pickup_address,
            delivery_address=delivery_address,
            receiver_name=receiver_name,
            receiver_phone=receiver_phone,
            package_content=data.get('package_content'),
            package_description=data.get('package_description'),
            package_weight=data.get('package_weight'),

            vehicle_type_id=vehicle_type_id,
            who_will_pay=who_will_pay,
            pickup_lat=pickup_coords.get('lat'),
            pickup_lng=pickup_coords.get('lng'),
            delivery_lat=delivery_coords.get('lat'),
            delivery_lng=delivery_coords.get('lng'),

            distance_straight_line_km=breakdown.get('straight_line_km'),
            distance_adjusted_km=breakdown.get('adjusted_distance_km'),
            distance_multiplier=breakdown.get('multiplier'),
            vehicle_price_per_km=breakdown.get('vehicle_price_per_km'),
            base_fare=breakdown.get('base_fare'),
            raw_cost=breakdown.get('raw_cost'),
            delivery_cost=breakdown.get('final_cost'),

            scheduled_time=datetime.strptime(data['scheduled_time'], '%Y-%m-%d %H:%M') if data.get('scheduled_time') else None,
            status='pending',
            payment_status='unpaid'
        )

        db.session.add(order)
        db.session.commit()

        # Notify all drivers (email + in-app)
        drivers = User.query.filter_by(role='driver').options(
            load_only(User.id, User.email, User.full_name)
        ).all()

        for driver in drivers:
            notif = NotificationLog(
                user_id=driver.id,
                title="New Delivery Task Available",
                message=f"A new delivery from {order.pickup_address} to {order.delivery_address} is available."
            )
            db.session.add(notif)

            # Email notification
            try:
                html_body = render_template(
                    'emails/driver_notification_order.html',
                    driver=driver,
                    order=order,
                    APP_name=APP_name,
                    logo_url=url_for('static', filename='images/jp.png', _external=True)
                )

                msg = Message(
                    subject="ðŸšš New Delivery Order Available",
                    recipients=[driver.email]
                )
                msg.html = html_body
                mail.send(msg)

            except Exception as email_err:
                print(f"Email send failed for {driver.email}: {email_err}")

        db.session.commit()

        return jsonify({'message': 'Order created and drivers notified.', 'order_id': order.id}), 201

    except KeyError as e:
        return jsonify({'error': f'Missing required field: {str(e)}'}), 400

    except Exception as e:
        db.session.rollback()
        return jsonify({'error': 'Order creation failed', 'details': str(e)}), 500

from sqlalchemy import func
from collections import defaultdict

@api_bp.route('/orders', methods=['GET'])
@jwt_required()
def list_customer_orders():
    try:
        user_id = int(get_jwt_identity())

        # Query params
        ref_filter = request.args.get('ref', '').strip()
        page = int(request.args.get('page', 1))
        per_page = int(request.args.get('per_page', 10))
        status_filter = request.args.get('status', '').strip()

        # Base query â€” only this customer's orders
        base_query = DeliveryOrder.query.filter_by(customer_id=user_id)

        # Apply filters
        if ref_filter:
            base_query = base_query.filter(DeliveryOrder.ref.ilike(f"%{ref_filter}%"))
        if status_filter:
            base_query = base_query.filter(DeliveryOrder.status.ilike(status_filter))

        # Pagination
        pagination = base_query.order_by(DeliveryOrder.created_at.desc()).paginate(
            page=page, per_page=per_page, error_out=False
        )

        # Group returned orders by status
        grouped_orders = defaultdict(list)
        for order in pagination.items:
            # grouped_orders[order.status].append(order.obj_to_dict())
            grouped_orders[ order.status ].append(order.obj_to_dict(include_relations=True))

        # Compute status summary based on the same filters (important!)
        status_counts_query = db.session.query(
            DeliveryOrder.status,
            func.count(DeliveryOrder.id)
        ).filter(DeliveryOrder.customer_id == user_id)

        # If filtering by ref should affect summary too:
        if ref_filter:
            status_counts_query = status_counts_query.filter(DeliveryOrder.ref.ilike(f"%{ref_filter}%"))

        # If filtering by status should also limit the summary:
        if status_filter:
            status_counts_query = status_counts_query.filter(DeliveryOrder.status.ilike(status_filter))

        status_counts_query = status_counts_query.group_by(DeliveryOrder.status).all()

        status_summary = {status: count for status, count in status_counts_query}

        return jsonify({
            'orders': grouped_orders,     # orders grouped by their status
            'pagination': {
                'page': pagination.page,
                'per_page': pagination.per_page,
                'total_pages': pagination.pages,
                'total_items': pagination.total
            },
            'status_summary': status_summary
        }), 200

    except Exception as e:
        return jsonify({
            'error': 'Failed to fetch orders',
            'details': str(e)
        }), 500



@api_bp.route('/orders/<int:order_id>', methods=['GET'])
@jwt_required()
def get_order(order_id):
    user_id = int(get_jwt_identity())
    order = DeliveryOrder.query.filter_by(id=order_id).first()


    if not order:
        return jsonify({'error': 'Order not found'}), 404

    # Allow only driver or customer involved in the order
    if user_id not in [order.customer_id, order.driver_id]:
        return jsonify({'error': 'Unauthorized'}), 403

    return jsonify({
        'order_details': order.obj_to_dict(),
        'created_at': order.created_at.isoformat(),

        'customer': {
            'id': order.customer.id,
            'name': order.customer.full_name,
            'phone': order.customer.phone,
            'email': order.customer.email,
            'address': order.customer.address
        } if order.customer else None,

        'driver': {
            'id': order.assigned_driver.id,
            'name': order.assigned_driver.full_name,
            'phone': order.assigned_driver.phone,
            'email': order.assigned_driver.email
        } if order.assigned_driver else None
    })

@api_bp.route('/get-location', methods=['GET'])
@jwt_required()
def get_location():
    user_id = get_jwt_identity()
    order_id = int(request.args.get("order_id"))
    loc = DriverLocation.query.filter_by(order_id=order_id).first()
    if loc:
        location = {"order_id": loc.id, "lat": loc.latitude, "long": loc.longitude, 'timestamp': loc.timestamp}
        return jsonify(location)
    return {'error': "No data found"}

# ---------------------- DRIVER ROUTES ----------------------
@api_bp.route('/driver/new-order', methods=['GET'])
@jwt_required()
def new_order():
    user_id = get_jwt_identity()

    # Query parameters
    query = DeliveryOrder.query.filter_by(status='pending').all()
    task_list = [t.obj_to_dict() for t in query]
    return jsonify(task_list)

@api_bp.route('/driver/tasks', methods=['GET'])
@jwt_required()
def driver_tasks():
    user_id = get_jwt_identity()

    # Query parameters
    status = request.args.get('status', 'all').lower()
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 10, type=int)

    # Base query
    query = DeliveryOrder.query.filter_by(driver_id=user_id)

    # Apply status filter
    if status == 'active':
        query = query.filter(DeliveryOrder.status.in_(['pending', 'assigned', 'picked_up', 'in_transit']))
    elif status == 'delivered':
        query = query.filter_by(status='delivered')
    elif status == 'cancelled':
        query = query.filter_by(status='cancelled')
    # 'all' returns everything

    # Pagination
    paginated = query.order_by(DeliveryOrder.created_at.desc()).paginate(page=page, per_page=per_page, error_out=False)

    task_list = []
    for task in paginated.items:
        task_data = task.obj_to_dict()
        task_list.append(task_data)

    return jsonify({
        'tasks': task_list,
        'total': paginated.total,
        'page': paginated.page,
        'pages': paginated.pages,
        'per_page': paginated.per_page
    })

@api_bp.route('/driver/accept/<int:order_id>', methods=['POST'])
@jwt_required()
def accept_order(order_id):
    user_id = get_jwt_identity()

    # Only allow driver to accept unassigned pending orders
    order = DeliveryOrder.query.filter_by(id=order_id, status='pending', driver_id=None).first()

    if not order:
        return jsonify({'error': 'Order not available for acceptance'}), 400

    # Assign driver and update status
    order.driver_id = user_id
    order.status = 'assigned'
    db.session.commit()

    return jsonify({'message': 'Order accepted successfully', 'order_details': order.obj_to_dict()}), 200


@api_bp.route('/driver/status/<int:order_id>', methods=['POST'])
@jwt_required()
def update_delivery_status(order_id):
    user_id = get_jwt_identity()
    order = DeliveryOrder.query.filter_by(id=order_id, driver_id=user_id).first()
    if not order:
        return jsonify({'error': 'Order not found or unauthorized'}), 404

    data = request.get_json()
    order.status = data.get('status')  # picked_up, in_transit, delivered
    db.session.commit()
    return jsonify({'message': 'Status updated', 'order_details': order.obj_to_dict()})


@api_bp.route('/driver/location', methods=['POST'])
@jwt_required()
def update_location():
    user_id = get_jwt_identity()
    data = request.get_json()

    loc = DriverLocation(driver_id=user_id, latitude=data['lat'], longitude=data['lng'])
    loc.order_id = data['order_id']
    db.session.add(loc)
    db.session.commit()
    return jsonify({'message': 'Location updated'})


# ---------------------- PAYMENTS ----------------------
@api_bp.route('/payment', methods=['POST'])
@jwt_required()
def record_payment():
    user_id = get_jwt_identity()
    data = request.get_json()

    order_id = data.get('order_id')
    order = DeliveryOrder.query.filter_by(id=order_id, customer_id=user_id).first()
    if not order:
        return jsonify({'error': 'Order not found or unauthorized'}), 404

    payment = Payment(
        order_id=order_id,
        method=data.get('method'),
        reference=data.get('reference'),
        amount=data.get('amount'),
        status='success',
        paid_at=datetime.utcnow()
    )
    order.payment_status = 'paid'
    db.session.add(payment)
    db.session.commit()
    return jsonify({'message': 'Payment recorded'})


# ---------------------- FEEDBACK ----------------------
@api_bp.route('/feedback', methods=['POST'])
@jwt_required()
def submit_feedback():
    user_id = get_jwt_identity()
    data = request.get_json()

    order_id = data.get('order_id')
    order = DeliveryOrder.query.filter_by(id=order_id, customer_id=user_id).first()
    if not order:
        return jsonify({'error': 'Order not found or unauthorized'}), 404

    feedback = Feedback(
        order_id=order_id,
        user_id=user_id,
        rating=data.get('rating'),
        comment=data.get('comment')
    )
    db.session.add(feedback)
    db.session.commit()
    return jsonify({'message': 'Feedback submitted'})


#Payment Gateway Route
def initialize_paystack_payment(email, amount, reference):
    url = "https://api.paystack.co/transaction/initialize"
    headers = {
        "Authorization": f"Bearer {PAYSTACK_KEY}",
        "Content-Type": "application/json",
    }

    payload = {
        "email": email,
        "amount": int(amount * 100),  # Paystack uses Kobo
        "reference": reference,
        "callback_url": url_for('api_bp.paystack_verify', _external=True)
    }

    try:
        # Note: verify=True is default. Set to False ONLY if SSL issues on shared hosting
        response = requests.post(url, json=payload, headers=headers, timeout=30)
        
        # Log the response for debugging (remove in production later)
        print(f"Paystack Response: {response.status_code} - {response.text[:500]}")
        
        if response.status_code == 403:
            # Return the actual response body from Paystack
            try:
                error_data = response.json()
            except:
                error_data = {"raw": response.text[:200]}
            return {"status": False, "message": "Forbidden - Check API key", "paystack_error": error_data}
        
        response.raise_for_status()  # Raise exception for other HTTP errors
        return response.json()
    except requests.exceptions.Timeout:
        return {"status": False, "message": "Payment gateway timeout. Please try again."}
    except requests.exceptions.ConnectionError as e:
        return {"status": False, "message": f"Unable to connect to payment gateway: {str(e)}"}
    except requests.exceptions.JSONDecodeError:
        # Log the raw response for debugging
        print(f"Paystack raw response: {response.status_code} - {response.text[:200]}")
        return {"status": False, "message": f"Invalid response from payment gateway: {response.status_code}"}
    except requests.exceptions.RequestException as e:
        return {"status": False, "message": f"Payment request failed: {str(e)}"}

@api_bp.route("/initiate-payment", methods=["POST"])
@jwt_required()
def initiate_payment():
    data = request.get_json()

    order_id = data.get("order_id")
    user_id = int(get_jwt_identity())  # Convert string to int for DB comparison

    order = DeliveryOrder.query.filter_by(id=int(order_id)).first()
    if not order:
        return jsonify({"error": "Order not found"}), 404

    # Validate delivery cost exists
    if not order.delivery_cost:
        return jsonify({"error": "Delivery cost not calculated for this order"}), 400

    amount = float(order.delivery_cost)
    reference = f"FLG-{uuid.uuid4().hex[:12]}"

    user = User.query.get(user_id)
    
    # Validate user and email exist (required for Paystack)
    if not user:
        return jsonify({"error": "User not found"}), 404
    if not user.email:
        return jsonify({"error": "User email is required for payment processing"}), 400

    # Create Payment Record
    payment = Payment(
        order_id=order.id,
        user_id=user.id,
        amount=amount,
        reference=reference,
        status="pending"
    )
    db.session.add(payment)
    db.session.commit()

    # Initialize with Paystack
    paystack_response = initialize_paystack_payment(
        email=user.email,
        amount=amount,
        reference=reference
    )

    if not paystack_response.get("status"):
        error_msg = paystack_response.get("message", "Unknown error")
        print(f"Paystack Error: {paystack_response}")  # Log full response
        return jsonify({
            "error": "Paystack initialization failed",
            "details": error_msg,
            "paystack_response": paystack_response
        }), 400

    # Payment URL Paystack returns
    payment_url = paystack_response["data"]["authorization_url"]

    return jsonify({
        "message": "Payment link generated",
        "payment_url": payment_url,
        "reference": reference
    }), 200

@api_bp.route("/paystack/verify", methods=["GET", "POST"])
def paystack_verify():
    data = request.args or request.get_json() or {}
    reference = data.get("reference")

    if not reference:
        return jsonify({"error": "Reference missing"}), 400

    # Verify from Paystack
    url = f"https://api.paystack.co/transaction/verify/{reference}"
    headers = {
        "Authorization": f"Bearer {PAYSTACK_KEY}",
    }
    response = requests.get(url, headers=headers).json()

    if not response.get("status"):
        return jsonify({"error": "Verification failed"}), 400

    status = response["data"]["status"]  # success / failed

    payment = Payment.query.filter_by(reference=reference).first()
    if not payment:
        return jsonify({"error": "Payment record not found"}), 404

    if status == "success":
        payment.status = "success"
        payment.order.payment_status = "paid"
    else:
        payment.status = "failed"

    payment.updated_at = datetime.utcnow()
    db.session.commit()

    return jsonify({"message": "Payment verified", "status": status}), 200

# ============================================
#   GET & UPDATE USER PROFILE (SAME ROUTE)
# ============================================
@api_bp.route('/user/profile', methods=['GET', 'PATCH'])
@jwt_required()
def user_profile():
    user = get_jwt_identity()
    profile = User.query.get_or_404(user)

    # -----------------------
    # GET USER PROFILE
    # -----------------------
    if request.method == 'GET':
        return jsonify({
            "status": "success",
            "user": profile.obj_to_dict()
        }), 200

    # -----------------------
    # UPDATE USER PROFILE
    # -----------------------
    if request.method == 'PATCH':
        data = request.get_json() or {}

        allowed_fields = ['full_name', 'phone', 'address']

        updated = False
        for field in allowed_fields:
            if field in data:
                setattr(profile, field, data[field])
                updated = True

        if updated:
            db.session.commit()

        return jsonify({
            "status": "success",
            "message": "Profile updated successfully",
            "user": profile.obj_to_dict()
        }), 200


@api_bp.route('/user/change-password', methods=['POST'])
@jwt_required()
def change_password():
    data = request.get_json() or {}

    old_password = data.get("old_password")
    new_password = data.get("new_password")

    if not old_password or not new_password:
        return jsonify({"status": "error", "message": "Both old and new passwords are required"}), 400
    user_id = get_jwt_identity()
    user = User.query.get_or_404(user_id)

    # Verify old password
    if not user.check_password(old_password):
        return jsonify({"status": "error", "message": "Old password is incorrect"}), 400

    # Set new password
    user.set_password(new_password)
    db.session.commit()

    return jsonify({
        "status": "success",
        "message": "Password changed successfully"
    }), 200


def generate_temp_password(length=8):
    chars = string.ascii_letters + string.digits
    return ''.join(random.choice(chars) for i in range(length))


@api_bp.route('/auth/forgot-password', methods=['POST'])
def forgot_password():
    data = request.get_json() or {}
    phone = data.get("phone")

    if not phone:
        return jsonify({"status": "error", "message": "Phone number is required"}), 400

    user = User.query.filter_by(phone=phone).first()

    if not user:
        return jsonify({"status": "error", "message": "User not found"}), 404

    temp_password = generate_temp_password()

    # Save hashed temporary password
    user.set_password(temp_password)
    db.session.commit()

    # TODO: SEND SMS or EMAIL
    # Email notification
    # try:
    html_body = render_template(
        'emails/forget_password.html',
        user=user,
        temporary_password=temp_password,
        APP_name=APP_name,
        logo_url=url_for('static', filename='images/jp.png', _external=True)
    )

    msg = Message(
        subject="PASSWORD RESET",
        recipients=[ user.email ]
    )
    msg.html = html_body
    mail.send(msg)

    # except Exception as email_err:
    #     print(f"Email send failed for {user.email}: {email_err}")

    return jsonify({
        "status": "success",
        "message": "A temporary password has been generated and sent to you."
    }), 200


# ---------------------- CUSTOMER SUPPORT ----------------------
@api_bp.route('/support', methods=['POST'])
@jwt_required(optional=True)
def submit_support():
    data = request.get_json() or {}

    subject = data.get('subject', '').strip()
    message_body = data.get('message', '').strip()
    customer_name = data.get('customer_name', '').strip()
    customer_email = data.get('customer_email', '').strip()
    customer_phone = data.get('customer_phone', '').strip()

    if not subject or not message_body:
        return jsonify({'status': 'error', 'message': 'Subject and message are required'}), 400

    # If JWT is provided, pull customer info from profile
    customer_id = None
    user_identity = get_jwt_identity()
    if user_identity:
        customer_id = int(user_identity)
        user = User.query.get(customer_id)
        if user:
            if not customer_name:
                customer_name = user.full_name
            if not customer_email:
                customer_email = user.email or ''
            if not customer_phone:
                customer_phone = user.phone or ''

    if not customer_name:
        return jsonify({'status': 'error', 'message': 'customer_name is required'}), 400

    ticket = SupportMessage(
        customer_id=customer_id,
        customer_name=customer_name,
        customer_email=customer_email,
        customer_phone=customer_phone,
        subject=subject,
        message=message_body,
        status='open'
    )
    db.session.add(ticket)
    db.session.commit()

    return jsonify({
        'status': 'success',
        'message': 'Support message submitted successfully. Our team will respond shortly.',
        'ticket_id': ticket.id
    }), 201
