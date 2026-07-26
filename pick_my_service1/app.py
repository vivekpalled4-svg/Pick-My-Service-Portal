from flask import Flask, render_template, request, redirect, url_for, session, flash
import os
from werkzeug.utils import secure_filename
from db_config import get_db_connection

app = Flask(__name__)
app.secret_key = 'bca_final_year_key'

# Initialize Database Tables
def init_db():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS feedback (
            id INT AUTO_INCREMENT PRIMARY KEY,
            username VARCHAR(255) NOT NULL,
            message TEXT NOT NULL,
            rating INT NOT NULL,
            is_read TINYINT(1) DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    conn.commit()
    cursor.close()
    conn.close()

init_db()

# ==========================================
# 1. MAIN PAGES
# ==========================================

@app.route('/')
def home():
    return render_template('home.html')

@app.route('/services')
def all_services():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute("SELECT * FROM service_type ORDER BY service_id DESC")
        available_services = cursor.fetchall()
    except:
        available_services = []
    cursor.close()
    conn.close()
    return render_template('all_services.html', services=available_services)

@app.route('/book')
def book_service():
    # 1. Security check
    if 'role' not in session:
        return redirect(url_for('login'))
        
    # 2. Connect to the database and fetch the Admin's services
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    try:
        cursor.execute("SELECT * FROM service_type ORDER BY service_id DESC")
        available_services = cursor.fetchall()
    except:
        available_services = []
        
    cursor.close()
    conn.close()
    
    # 3. Pass the services to your HTML page! (This is the magic step)
    return render_template('book_service.html', services=available_services)

@app.route('/submit_booking', methods=['POST'])
def submit_booking():
    if 'username' not in session:
        return redirect(url_for('login'))
    
    username = session['username']
    
    vehicle_type = request.form['vehicle_type']
    vehicle_model = request.form['vehicle_model']
    pickup_date = request.form['pickup_date']
    pickup_time = request.form.get('pickup_time', '')
    address = request.form['address']
    
    # Grab the total price from our new hidden input
    total_price = request.form['total_price']
    
    # Get all checked services and join them with a comma
    selected_services = request.form.getlist('service_names')
    service_names_string = ", ".join(selected_services)
    
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Save EVERYTHING, including the new total_price into bookings1!
    cursor.execute('''
        INSERT INTO bookings1 (username, vehicle_type, vehicle_model, service_type, pickup_date, pickup_time, address, total_price, status)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
    ''', (username, vehicle_type, vehicle_model, service_names_string, pickup_date, pickup_time, address, total_price, 'Pending'))
    
    conn.commit()
    cursor.close()
    conn.close()
    
    return redirect(url_for('dashboard'))
    


# ==========================================
# 2. DASHBOARDS
# ==========================================

@app.route('/dashboard')
def dashboard():
    if 'role' not in session:
        return redirect(url_for('login'))
    
    username = session['username']
    
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True) 
    
    # 1. Fetch user's bookings from bookings1
    try:
        cursor.execute("SELECT * FROM bookings1 WHERE username = %s ORDER BY id DESC", (username,))
        user_bookings = cursor.fetchall()
    except:
        user_bookings = []
        
    # 2. Fetch live service menu & pricing
    try:
        cursor.execute("SELECT * FROM service_type ORDER BY service_id DESC")
        available_services = cursor.fetchall()
    except:
        available_services = []

    # --- NEW: FETCH NOTIFICATIONS FOR THE BELL ICON ---
    try:
        # Get all service reports sent by admin for this user
        cursor.execute("SELECT * FROM service_notifications WHERE username = %s ORDER BY id DESC", (username,))
        notifications = cursor.fetchall()

        # Count how many are still 'Unread' for the red dot
        cursor.execute("SELECT COUNT(*) as unread FROM service_notifications WHERE username = %s AND status = 'Unread'", (username,))
        unread_data = cursor.fetchone()
        unread_count = unread_data['unread'] if unread_data else 0
    except:
        notifications = []
        unread_count = 0
        
    cursor.close()
    conn.close()

    # --- Calculate the numbers for the Stat Cards ---
    total_count = len(user_bookings)
    upcoming_count = 0
    completed_count = 0
    
    for b in user_bookings:
        # If it is Pending or Admin Accepted it, it's Upcoming
        if b['status'] == 'Pending' or b['status'] == 'Confirmed' or b['status'] == 'Accepted':
            upcoming_count += 1
        # If the service is totally finished
        elif b['status'] == 'Completed':
            completed_count += 1

    # Pass everything to the HTML (Added notifications and unread_count here)
    return render_template('user_dashboard.html', 
                           username=username, 
                           bookings=user_bookings, 
                           services=available_services,
                           total_count=total_count,
                           upcoming_count=upcoming_count,
                           completed_count=completed_count,
                           unread_count=unread_count,
                           notifications=notifications)

@app.route('/manage_pickup', methods=['GET', 'POST'])
def manage_pickup():
    if session.get('role') != 'admin':
        return redirect(url_for('login'))
    
    booking = None
    existing_pickup = None
    success = None
    error = None
    
    if request.method == 'POST':
        action = request.form.get('action')
        
        if action == 'search':
            booking_id = request.form.get('booking_id')
            # Handle potential #B- prefix
            if booking_id.startswith('#B-'):
                booking_id = booking_id[3:]
                
            conn = get_db_connection()
            cursor = conn.cursor(dictionary=True)
            cursor.execute("SELECT * FROM bookings1 WHERE id = %s", (booking_id,))
            booking = cursor.fetchone()
            
            if booking:
                if booking['status'] == 'Pending':
                    error = f"Booking #{booking_id} is still Pending. Please Accept it from the Dashboard first."
                    booking = None
                else:
                    cursor.execute("SELECT * FROM pickups WHERE booking_id = %s", (booking_id,))
                    existing_pickup = cursor.fetchone()
            else:
                error = f"No booking found with ID #{booking_id}"
            cursor.close()
            conn.close()
            
        elif action == 'assign':
            booking_id = request.form.get('booking_id')
            username = request.form.get('username')
            person_name = request.form.get('person_name')
            mobile_number = request.form.get('mobile_number')
            
            # Handle File Upload
            file = request.files.get('picture_file')
            picture_path = ""
            if file:
                filename = secure_filename(f"pickup_{booking_id}_{file.filename}")
                upload_folder = 'static/uploads/pickups'
                if not os.path.exists(upload_folder):
                    os.makedirs(upload_folder)
                file.save(os.path.join(upload_folder, filename))
                picture_path = f"/static/uploads/pickups/{filename}"
            
            conn = get_db_connection()
            cursor = conn.cursor()
            try:
                cursor.execute("""
                    INSERT INTO pickups (booking_id, person_name, mobile_number, picture_path)
                    VALUES (%s, %s, %s, %s)
                """, (booking_id, person_name, mobile_number, picture_path))
                
                # Notify User
                message = f"Pickup personnel {person_name} (Mob: {mobile_number}) has been assigned to your booking #B-{booking_id}."
                cursor.execute("""
                    INSERT INTO service_notifications (booking_id, username, message, notification_type)
                    VALUES (%s, %s, %s, %s)
                """, (booking_id, username, message, 'Pickup'))
                
                conn.commit()
                success = f"Pickup personnel successfully assigned to Booking #{booking_id}!"
            except Exception as e:
                error = f"Error: {str(e)}"
            finally:
                cursor.close()
                conn.close()
                
    return render_template('manage_pickup.html', booking=booking, existing_pickup=existing_pickup, success=success, error=error)

@app.route('/pickup_history')
def pickup_history():
    if 'username' not in session:
        return redirect(url_for('login'))
        
    username = session['username']
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    # Join pickups with bookings1 to get vehicle details
    cursor.execute("""
        SELECT p.*, b.vehicle_model, b.pickup_date, b.pickup_time, b.address 
        FROM pickups p 
        JOIN bookings1 b ON p.booking_id = b.id 
        WHERE b.username = %s 
        ORDER BY p.id DESC
    """, (username,))
    pickups = cursor.fetchall()
    
    cursor.close()
    conn.close()
    return render_template('pickup_history.html', pickups=pickups)

@app.route('/my_bookings')
def my_bookings():
    if 'role' not in session:
        return redirect(url_for('login'))
    
    username = session['username']
    
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True) 
    
    # Fetch user's bookings from bookings1 table
    try:
        cursor.execute("SELECT * FROM bookings1 WHERE username = %s ORDER BY id DESC", (username,))
        user_bookings = cursor.fetchall()
    except:
        user_bookings = []
        
    cursor.close()
    conn.close()

    return render_template('my_bookings.html', bookings=user_bookings)

@app.route('/profile')
def profile():
    if 'username' not in session:
        return redirect(url_for('login'))
        
    username = session['username']
    
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    try:
        # Fetch ALL data for this user from your database
        cursor.execute("SELECT * FROM users WHERE username = %s", (username,))
        user_data = cursor.fetchone()
    except:
        user_data = {'username': username}
        
    cursor.close()
    conn.close()
    
    return render_template('profile.html', user=user_data)

@app.route('/contact')
def contact():
    if 'username' not in session:
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM feedback ORDER BY created_at DESC LIMIT 5")
    recent_feedback = cursor.fetchall()
    cursor.close()
    conn.close()
    
    return render_template('contact.html', feedbacks=recent_feedback)

@app.route('/submit_contact', methods=['POST'])
def submit_contact():
    if 'username' not in session:
        return redirect(url_for('login'))
        
    username = session['username']
    message = request.form.get('message')
    rating = request.form.get('rating')
    
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("INSERT INTO feedback (username, message, rating) VALUES (%s, %s, %s)", (username, message, rating))
    conn.commit()
    cursor.close()
    conn.close()
    
    flash('Thank you for contacting us! We will get back to you soon.', 'success')
    return redirect(url_for('contact'))

@app.route('/admin_feedback')
def admin_feedback():
    if session.get('role') != 'admin':
        return redirect(url_for('login'))
        
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    # Mark all as read when admin visits the page
    cursor.execute("UPDATE feedback SET is_read = 1 WHERE is_read = 0")
    conn.commit()
    
    cursor.execute("SELECT * FROM feedback ORDER BY created_at DESC")
    all_feedback = cursor.fetchall()
    cursor.close()
    conn.close()
    
    return render_template('admin_feedback.html', feedbacks=all_feedback)


@app.route('/admin_dashboard')
def admin_dashboard():
    # Security check
    if 'role' not in session or session['role'] != 'admin':
        return redirect(url_for('login'))
        
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    try:
        # 1. Total Bookings
        cursor.execute("SELECT COUNT(*) as total FROM bookings1")
        total_bookings = cursor.fetchone()['total']
        
        # 2. Revenue (Sum of final_amount where payment_status = 'Success')
        cursor.execute("SELECT SUM(final_amount) as revenue FROM service_notifications WHERE payment_status = 'Success'")
        revenue_data = cursor.fetchone()
        revenue = revenue_data['revenue'] if revenue_data['revenue'] else 0
        
        # 3. Pending Requests
        cursor.execute("SELECT COUNT(*) as pending FROM bookings1 WHERE status = 'Pending'")
        pending_requests = cursor.fetchone()['pending']
        
        # 4. Active Users (Total registered users)
        cursor.execute("SELECT COUNT(*) as active_users FROM users")
        active_users = cursor.fetchone()['active_users']

        # 5. UNREAD FEEDBACK (For Notifications)
        cursor.execute("SELECT COUNT(*) as unread FROM feedback WHERE is_read = 0")
        unread_feedback_count = cursor.fetchone()['unread']
        
        # 6. Fetch ALL real bookings for the table
        cursor.execute("SELECT * FROM bookings1 ORDER BY id DESC")
        all_bookings = cursor.fetchall()
    except Exception as e:
        print(f"Error fetching dashboard stats: {e}")
        total_bookings = revenue = pending_requests = active_users = unread_feedback_count = 0
        all_bookings = []
    finally:
        cursor.close()
        conn.close()
        
    # Pass everything to the HTML page
    return render_template('admin_dashboard.html', 
                           bookings=all_bookings,
                           total_bookings=total_bookings,
                           total_revenue=revenue,
                           pending_count=pending_requests,
                           active_users=active_users,
                           unread_feedback_count=unread_feedback_count)

@app.route('/manage_bookings', methods=['GET', 'POST'])
def manage_bookings():
    # Make sure only admin can access
    if session.get('role') != 'admin':
        return redirect(url_for('login'))
        
    booking_data = None
    error_msg = None
    success_msg = None

    if request.method == 'POST':
        action = request.form.get('action')
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        # Action 1: Searching for the Booking ID
        if action == 'search':
            b_id = request.form.get('search_id')
            # Clean the ID just in case admin types "#B-7" instead of just "7"
            clean_id = b_id.replace('#B-', '').strip() 
            
            cursor.execute("SELECT * FROM bookings1 WHERE id = %s", (clean_id,))
            booking_data = cursor.fetchone()

            if not booking_data:
                error_msg = f"No booking found with ID #{clean_id}"
            elif booking_data['status'] not in ['Confirmed', 'Accepted']:
                error_msg = f"Booking #{clean_id} is currently '{booking_data['status']}'. You can only manage Confirmed bookings."
                booking_data = None # Hide the form
            else:
                # Check if pickup personnel is assigned!
                cursor.execute("SELECT * FROM pickups WHERE booking_id = %s", (clean_id,))
                pickup_assigned = cursor.fetchone()
                
                if not pickup_assigned:
                    error_msg = f"Pickup personnel not assigned for Booking #{clean_id}. Please assign one from 'Manage Pickup' first."
                    booking_data = None # Hide the form
                else:
                    success_msg = f"Booking #{clean_id} retrieved! Please fill out the service report."

        # Action 2: Submitting the Final Service Report & Invoicing
        elif action == 'submit_report':
            b_id = request.form.get('booking_id')
            username = request.form.get('username')
            problem = request.form.get('vehicle_problem')
            repair = request.form.get('repair_done')
            
            # This captures the Final Price from your Admin form input
            final_p = request.form.get('final_cost') 
            delivery = request.form.get('delivery_time')

            try:
                # Save the full report for the customer to see in their History
                cursor.execute("""
                    INSERT INTO service_notifications 
                    (booking_id, username, vehicle_problem, repair_done, final_amount, delivery_time)
                    VALUES (%s, %s, %s, %s, %s, %s)
                """, (b_id, username, problem, repair, final_p, delivery))
                
                # IMPORTANT: Change the status to 'Completed' so it moves out of active bookings
                cursor.execute("UPDATE bookings1 SET status = 'Completed' WHERE id = %s", (b_id,))
                
                conn.commit()
                success_msg = f"Service Report and Final Invoice for Booking #{b_id} sent successfully!"
            except Exception as e:
                conn.rollback()
                error_msg = f"Database Error: {str(e)}"
                print("Error:", e)

        cursor.close()
        conn.close()

    return render_template('manage_bookings.html', booking=booking_data, error=error_msg, success=success_msg)


@app.route('/update_payment_choice', methods=['POST'])
def update_payment_choice():
    if 'role' not in session:
        return redirect(url_for('login'))
        
    booking_id = request.form.get('booking_id')
    choice = request.form.get('choice')
    
    conn = get_db_connection()
    cursor = conn.cursor()
    
    if choice == 'UPI' or choice == 'Online':
        cursor.execute("""
            UPDATE service_notifications 
            SET user_payment_choice = %s, payment_status = 'Success'
            WHERE booking_id = %s
        """, (choice, booking_id))
    else:
        cursor.execute("""
            UPDATE service_notifications 
            SET user_payment_choice = %s 
            WHERE booking_id = %s
        """, (choice, booking_id))
    
    conn.commit()
    cursor.close()
    conn.close()
    
    return redirect(url_for('payments'))


@app.route('/service_history')
def service_history():
    if 'role' not in session:
        return redirect(url_for('login'))
    
    username = session['username']
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    # We join bookings1 with service_notifications to get final_amount and user choice
    query = """
        SELECT b.*, n.vehicle_problem, n.repair_done, n.delivery_time, 
               n.final_amount, n.user_payment_choice, n.payment_status 
        FROM bookings1 b 
        LEFT JOIN service_notifications n ON b.id = n.booking_id 
        WHERE b.username = %s AND (n.final_amount IS NOT NULL OR n.id IS NULL)
        ORDER BY b.id DESC
    """
    cursor.execute(query, (username,))
    history = cursor.fetchall()
    
    cursor.close()
    conn.close()
    
    return render_template('service_history.html', history=history)


@app.route('/confirm_payment/<int:booking_id>', methods=['POST'])
def confirm_payment(booking_id):
    if 'role' not in session:
        return redirect(url_for('login'))
        
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Mark payment as successful!
    cursor.execute("""
        UPDATE service_notifications 
        SET payment_status = 'Success' 
        WHERE booking_id = %s
    """, (booking_id,))
    
    conn.commit()
    cursor.close()
    conn.close()
    
    flash('Payment marked as successfully paid!', 'success')
    return redirect(url_for('customer_history'))


@app.route('/payments')
def payments():
    # Security check: Ensure the user is logged in
    if 'username' not in session:
        return redirect(url_for('login'))
        
    username = session['username']
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    query = """
        SELECT b.*, n.final_amount, n.user_payment_choice, n.payment_status, n.delivery_time
        FROM bookings1 b 
        JOIN service_notifications n ON b.id = n.booking_id 
        WHERE b.username = %s AND n.final_amount IS NOT NULL
        ORDER BY b.id DESC
    """
    cursor.execute(query, (username,))
    payment_data = cursor.fetchall()
    
    cursor.close()
    conn.close()
    
    return render_template('payments.html', payments=payment_data)


@app.route('/customer_history')
def customer_history():
    # Security check for admin
    if session.get('role') != 'admin':
        return redirect(url_for('login'))
        
    status_filter = request.args.get('status')
    
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    # Base query
    query = """
        SELECT b.id, b.username, b.vehicle_model, b.service_type, n.final_amount, n.payment_status, n.delivery_time, n.user_payment_choice
        FROM bookings1 b
        JOIN service_notifications n ON b.id = n.booking_id
    """
    
    # Apply filter if requested
    if status_filter == 'Paid':
        query += " WHERE n.payment_status = 'Success'"
    
    query += " ORDER BY n.delivery_time DESC"
    
    cursor.execute(query)
    all_history = cursor.fetchall()
    
    cursor.close()
    conn.close()
    
    return render_template('customer_history.html', history=all_history, is_revenue_view=(status_filter == 'Paid'))
    

@app.route('/update_booking_status/<int:booking_id>/<string:new_status>')
def update_booking_status(booking_id, new_status):
    if 'role' not in session or session['role'] != 'admin':
        return redirect(url_for('login'))
        
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Update the status to 'Confirmed' or 'Rejected' in the database
    cursor.execute("UPDATE bookings1 SET status = %s WHERE id = %s", (new_status, booking_id))
    conn.commit()
    
    cursor.close()
    conn.close()
    
    # Refresh the page so the admin sees the updated status
    return redirect(url_for('admin_dashboard'))

@app.route('/admin_services')
def admin_services():
    # Security Check
    if 'role' not in session or session['role'] != 'admin':
        return redirect(url_for('login'))
        
    # Fetch all existing services to display in the table
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM service_type ORDER BY service_id DESC")
    services = cursor.fetchall()
    cursor.close()
    conn.close()
    
    return render_template('admin_services.html', services=services)

@app.route('/add_service', methods=['POST'])
def add_service():
    # Security Check
    if 'role' not in session or session['role'] != 'admin':
        return redirect(url_for('login'))
        
    # Grab data from the form
    service_name = request.form['service_name']
    description = request.form['description']
    estimated_cost = request.form['estimated_cost']
    
    # Insert into the database
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO service_type (service_name, description, estimated_cost) 
        VALUES (%s, %s, %s)
    ''', (service_name, description, estimated_cost))
    
    conn.commit()
    cursor.close()
    conn.close()
    
    # Refresh the page to show the new service
    return redirect(url_for('admin_services'))

@app.route('/admin_users')
def admin_users():
    # Security Check
    if 'role' not in session or session['role'] != 'admin':
        return redirect(url_for('login'))
        
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    try:
        cursor.execute("SELECT id, username, email, phone, security_question FROM users ORDER BY id DESC")
        all_users = cursor.fetchall()
    except Exception as e:
        print(f"Error fetching users: {e}")
        all_users = []
    finally:
        cursor.close()
        conn.close()
        
    return render_template('admin_users.html', users=all_users)

@app.route('/track_shop')
def track_shop():
    if 'role' not in session:
        return redirect(url_for('login'))
        
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    # Fetch all bookings for tracking (simplified for demo)
    try:
        cursor.execute("SELECT id, vehicle_model, service_type, pickup_date, status FROM bookings1 ORDER BY id DESC")
        all_bookings = cursor.fetchall()
    except:
        all_bookings = []
        
    cursor.close()
    conn.close()
    return render_template('track_shop.html', bookings=all_bookings)


# ==========================================
# 3. AUTHENTICATION (LOGIN & REGISTER)
# ==========================================

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        
        # Hardcoded admin check as backup
        if username == 'admin' and password == 'admin123':
            session['username'] = 'admin'
            session['role'] = 'admin'
            return redirect(url_for('admin_dashboard'))

        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        
        # 1. Check Admin Table first
        cursor.execute("SELECT * FROM admin WHERE username = %s AND password = %s", (username, password))
        admin = cursor.fetchone()
        
        if admin:
            session['username'] = admin['username']
            session['role'] = 'admin'
            cursor.close()
            conn.close()
            return redirect(url_for('admin_dashboard'))
            
        # 2. Check Users Table
        cursor.execute("SELECT * FROM users WHERE username = %s AND password = %s", (username, password))
        customer = cursor.fetchone()
        
        cursor.close()
        conn.close()
        
        if customer:
            session['username'] = customer['username']
            session['role'] = 'customer'
            return redirect(url_for('dashboard'))
        else:
            return render_template('login.html', login_error="Incorrect username or password.", active_panel="login")
            
    return render_template('login.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        email = request.form.get('email')
        phone = request.form.get('phone')
        security_question = request.form.get('security_question')
        security_answer = request.form.get('security_answer')
        
        conn = get_db_connection()
        cursor = conn.cursor()
        
        try:
            cursor.execute(
                'INSERT INTO users (username, password, email, phone, security_question, security_answer) VALUES (%s, %s, %s, %s, %s, %s)', 
                (username, password, email, phone, security_question, security_answer)
            )
            conn.commit()
            flash('Account created successfully!', 'success')
        except Exception as e:
            flash(f'Error: {str(e)}', 'error')
        finally:
            cursor.close()
            conn.close()
        
        return redirect(url_for('login'))
        
    return render_template('login.html', active_panel='register')

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('home'))

if __name__ == '__main__':
    app.run(debug=True, port=5001)