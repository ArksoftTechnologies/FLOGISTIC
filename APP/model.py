from . import db
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, date
today_raw = date.today()
today = date.isoformat(today_raw)
month = f"{ today_raw.month }-{ today_raw.year }"
from sqlalchemy.orm import relationship
import uuid
from sqlalchemy.inspection import inspect


class User(UserMixin, db.Model):
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=True)
    phone = db.Column(db.String(20), unique=True, nullable=False)
    password_hash = db.Column(db.String(128), nullable=False)
    address = db.Column(db.String(255), nullable=True)
    role = db.Column(db.String(20), nullable=False)  # 'customer', 'driver', 'admin'
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    orders_as_customer = db.relationship(
        'DeliveryOrder',
        foreign_keys='DeliveryOrder.customer_id',
        back_populates='customer',
        lazy=True
    )
    orders_as_driver = db.relationship(
        'DeliveryOrder',
        foreign_keys='DeliveryOrder.driver_id',
        back_populates='assigned_driver',
        lazy=True
    )
    feedbacks = db.relationship('Feedback', backref='author', lazy=True)

    # 🔹 Password helpers
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    # 🔹 Safe serialization
    def obj_to_dict(self):
        """Safe user serialization (no password, no deep recursion)."""
        return {
            'id': self.id,
            'full_name': self.full_name,
            'email': self.email,
            'phone': self.phone,
            'role': self.role,
            'is_active': self.is_active,
            'created_at': self.created_at.isoformat() if self.created_at else None
        }

class VehicleType(db.Model):
    __tablename__ = 'vehicle_types'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)   # e.g., bike, car, truck
    price_per_distance = db.Column(db.Float, nullable=False)        # cost per km
    base_fare = db.Column(db.Float, default=0.0)                    # minimum cost
    distance_multiplier = db.Column(db.Float, default=1.2)          # <-- NEW
    status = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def obj_to_dict(self):
        """
        Return a dictionary of all columns and their values.
        """
        return {c.key: getattr(self, c.key) for c in inspect(self).mapper.column_attrs}

class DeliveryOrder(db.Model):
    __tablename__ = 'delivery_orders'

    id = db.Column(db.Integer, primary_key=True)
    ref = db.Column(
        db.String(8),
        unique=True,
        nullable=False,
        default=lambda: uuid.uuid4().hex[:8].upper()
    )

    customer_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    driver_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)

    pickup_address = db.Column(db.String(255), nullable=False)
    delivery_address = db.Column(db.String(255), nullable=False)

    receiver_name = db.Column(db.String(120), nullable=True)
    receiver_phone = db.Column(db.String(20), nullable=True)

    package_content = db.Column(db.String(120), nullable=True)
    package_description = db.Column(db.Text, nullable=True)
    package_weight = db.Column(db.Float, nullable=True)  # in kg or specified unit

    # Cost & Distance Fields
    vehicle_type_id = db.Column(db.Integer, db.ForeignKey('vehicle_types.id'), nullable=False)
    who_will_pay = db.Column(db.String(50), nullable=True)  # sender, receiver, third_party
    pickup_lat = db.Column(db.Float, nullable=True)
    pickup_lng = db.Column(db.Float, nullable=True)
    delivery_lat = db.Column(db.Float, nullable=True)
    delivery_lng = db.Column(db.Float, nullable=True)

    distance_straight_line_km = db.Column(db.Float, nullable=True)
    distance_adjusted_km = db.Column(db.Float, nullable=True)
    distance_multiplier = db.Column(db.Float, nullable=True)
    vehicle_price_per_km = db.Column(db.Float, nullable=True)
    base_fare = db.Column(db.Float, nullable=True)
    raw_cost = db.Column(db.Float, nullable=True)
    delivery_cost = db.Column(db.Float, nullable=True)  # final_cost

    set_cost_per_distance = db.Column(db.Float, nullable=True)  # optional manual override
    scheduled_time = db.Column(db.DateTime, nullable=True)

    status = db.Column(db.String(50), default='pending')
    payment_status = db.Column(db.String(50), default='unpaid')  # unpaid, paid, cash

    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    payments = db.relationship('Payment', backref='order', lazy=True)
    feedback = db.relationship('Feedback', backref='order', uselist=False)

    # Define relationships explicitly if not already done
    # DeliveryOrder relationships (matching back_populates)
    customer = db.relationship(
        'User',
        foreign_keys=[ customer_id ],
        back_populates='orders_as_customer'
    )

    assigned_driver = db.relationship(
        'User',
        foreign_keys=[ driver_id ],
        back_populates='orders_as_driver'
    )

    def obj_to_dict(self, include_relations=True):
        """Return a dictionary of all columns, with optional related objects."""
        base_dict = {c.key: getattr(self, c.key) for c in inspect(self).mapper.column_attrs}

        if include_relations:
            # Add customer info
            base_dict['customer'] = (
                self.customer.obj_to_dict() if self.customer else None
            )

            # Add driver info
            base_dict['driver'] = (
                self.assigned_driver.obj_to_dict() if self.assigned_driver else None
            )

        return base_dict




class DriverLocation(db.Model):
    __tablename__ = 'driver_locations'
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('delivery_orders.id'), nullable=True)
    driver_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)


class Vehicle(db.Model):
    __tablename__ = 'vehicles'

    id = db.Column(db.Integer, primary_key=True)
    driver_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    type = db.Column(db.String(50))  # bike, van, truck
    plate_number = db.Column(db.String(20), unique=True)
    status = db.Column(db.String(20), default='active')  # active, inactive
    registered_at = db.Column(db.DateTime, default=datetime.utcnow)


# class Payment(db.Model):
#     __tablename__ = 'payments'
#
#     id = db.Column(db.Integer, primary_key=True)
#     order_id = db.Column(db.Integer, db.ForeignKey('delivery_orders.id'), nullable=False)
#     method = db.Column(db.String(50))  # paystack, flutterwave, cash
#     reference = db.Column(db.String(100), unique=True)
#     amount = db.Column(db.Float, nullable=False)
#     status = db.Column(db.String(20), default='pending')  # pending, success, failed
#     paid_at = db.Column(db.DateTime)


class Feedback(db.Model):
    __tablename__ = 'feedback'

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('delivery_orders.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    rating = db.Column(db.Integer)  # 1 to 5
    comment = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class NotificationLog(db.Model):
    __tablename__ = 'notification_logs'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    title = db.Column(db.String(255), nullable=True)  # ✅ Add this
    type = db.Column(db.String(50))  # sms, email, in-app
    message = db.Column(db.Text)
    status = db.Column(db.String(20), default='sent')  # sent, failed
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class RouteLog(db.Model):
    __tablename__ = 'route_logs'

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('delivery_orders.id'), nullable=False)
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)


class Payment(db.Model):
    __tablename__ = 'payments'

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('delivery_orders.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)

    amount = db.Column(db.Float, nullable=False)
    reference = db.Column(db.String(100), unique=True, nullable=False)
    status = db.Column(db.String(20), default="pending")  # pending, success, failed

    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow)

    # order = db.relationship("DeliveryOrder", backref="payment")
    # user = db.relationship("User")


class SupportMessage(db.Model):
    __tablename__ = 'support_messages'

    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)

    # Customer details (captured in case they are not registered)
    customer_name = db.Column(db.String(120), nullable=False)
    customer_email = db.Column(db.String(120), nullable=True)
    customer_phone = db.Column(db.String(20), nullable=True)

    subject = db.Column(db.String(255), nullable=False)
    message = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(20), default='open')  # open, in_review, closed
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow)

    customer = db.relationship('User', foreign_keys=[customer_id], backref='support_messages')

    def obj_to_dict(self):
        return {
            'id': self.id,
            'customer_id': self.customer_id,
            'customer_name': self.customer_name,
            'customer_email': self.customer_email,
            'customer_phone': self.customer_phone,
            'subject': self.subject,
            'message': self.message,
            'status': self.status,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }
