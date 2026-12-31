from datetime import datetime
from decimal import Decimal, InvalidOperation
from flask import Flask, render_template, request, redirect, url_for, flash
from werkzeug.security import generate_password_hash
import psycopg2
from config import Config
from database import get_db_connection

app = Flask(__name__)
app.config.from_object(Config)


def mask_card_number(last4):
    """Return a masked 16-digit card representation showing only the last 4 digits."""
    return f"**** **** **** {last4}"


def validate_card_number(card_num):
    """Validate that a card number contains exactly 16 digits."""
    cleaned = card_num.replace(" ", "").replace("-", "")
    if not cleaned.isdigit() or len(cleaned) != 16:
        return None
    return cleaned


def validate_pin(pin):
    """Validate that a PIN is strictly 4 digits."""
    if not pin or not pin.isdigit() or len(pin) != 4:
        return False
    return True


# =========================================================
# 1. DASHBOARD ROUTE
# =========================================================
@app.route('/')
def dashboard():
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()

        cur.execute("SELECT COUNT(*) AS total FROM Customers;")
        total_customers = cur.fetchone()['total']

        cur.execute("SELECT COUNT(*) AS total FROM ATM_Cards;")
        total_cards = cur.fetchone()['total']

        cur.execute("SELECT COUNT(*) AS total FROM ATM_Cards WHERE Card_Status = 'Active';")
        active_cards = cur.fetchone()['total']

        cur.execute("SELECT COUNT(*) AS total FROM ATM_Cards WHERE Card_Status = 'Blocked';")
        blocked_cards = cur.fetchone()['total']

        cur.execute("SELECT COUNT(*) AS total FROM Transactions;")
        total_transactions = cur.fetchone()['total']

        # Recent 5 transactions for quick overview on dashboard
        cur.execute("""
            SELECT t.Transaction_ID, t.Transaction_Type, t.Transaction_Amount,
                   t.Transaction_Date, t.Transaction_Status,
                   c.Full_Name, a.Card_Last4
            FROM Transactions t
            JOIN Customers c ON t.Customer_ID = c.Customer_ID
            JOIN ATM_Cards a ON t.Card_ID = a.Card_ID
            ORDER BY t.Transaction_Date DESC
            LIMIT 5;
        """)
        recent_transactions = cur.fetchall()
        for tx in recent_transactions:
            tx['Masked_Card'] = mask_card_number(tx['card_last4'])

        stats = {
            'total_customers': total_customers,
            'total_cards': total_cards,
            'active_cards': active_cards,
            'blocked_cards': blocked_cards,
            'total_transactions': total_transactions
        }
        return render_template('dashboard.html', stats=stats, recent_transactions=recent_transactions)
    except Exception as e:
        flash(f"Error loading dashboard: {str(e)}", "danger")
        return render_template('dashboard.html', stats={}, recent_transactions=[])
    finally:
        if conn:
            conn.close()


# =========================================================
# 2. CUSTOMER MANAGEMENT ROUTES
# =========================================================
@app.route('/customers')
def customers():
    search_query = request.args.get('q', '').strip()
    search_field = request.args.get('field', 'all').strip()
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()

        base_sql = "SELECT * FROM Customers"
        params = []

        if search_query:
            if search_field == 'customer_id' and search_query.isdigit():
                base_sql += " WHERE Customer_ID = %s"
                params.append(int(search_query))
            elif search_field == 'full_name':
                base_sql += " WHERE Full_Name ILIKE %s"
                params.append(f"%{search_query}%")
            elif search_field == 'cnic':
                base_sql += " WHERE CNIC ILIKE %s"
                params.append(f"%{search_query}%")
            elif search_field == 'phone':
                base_sql += " WHERE Phone_Number ILIKE %s"
                params.append(f"%{search_query}%")
            elif search_field == 'account_number':
                base_sql += " WHERE Account_Number ILIKE %s"
                params.append(f"%{search_query}%")
            else:
                if search_query.isdigit():
                    base_sql += """
                        WHERE Customer_ID = %s
                           OR Full_Name ILIKE %s
                           OR CNIC ILIKE %s
                           OR Phone_Number ILIKE %s
                           OR Account_Number ILIKE %s
                    """
                    params.extend([
                        int(search_query),
                        f"%{search_query}%",
                        f"%{search_query}%",
                        f"%{search_query}%",
                        f"%{search_query}%"
                    ])
                else:
                    base_sql += """
                        WHERE Full_Name ILIKE %s
                           OR CNIC ILIKE %s
                           OR Phone_Number ILIKE %s
                           OR Account_Number ILIKE %s
                    """
                    params.extend([
                        f"%{search_query}%",
                        f"%{search_query}%",
                        f"%{search_query}%",
                        f"%{search_query}%"
                    ])

        base_sql += " ORDER BY Customer_ID DESC;"
        cur.execute(base_sql, tuple(params))
        customer_list = cur.fetchall()

        return render_template(
            'customers.html',
            customers=customer_list,
            search_query=search_query,
            search_field=search_field
        )
    except Exception as e:
        flash(f"Error retrieving customers: {str(e)}", "danger")
        return render_template('customers.html', customers=[], search_query=search_query, search_field=search_field)
    finally:
        if conn:
            conn.close()


@app.route('/customers/add', methods=['GET', 'POST'])
def add_customer():
    if request.method == 'POST':
        full_name = request.form.get('full_name', '').strip()
        father_name = request.form.get('father_name', '').strip()
        cnic = request.form.get('cnic', '').strip()
        phone_number = request.form.get('phone_number', '').strip()
        email = request.form.get('email', '').strip()
        address = request.form.get('address', '').strip()
        date_of_birth = request.form.get('date_of_birth', '').strip()
        account_number = request.form.get('account_number', '').strip()
        account_type = request.form.get('account_type', '').strip()
        account_balance_str = request.form.get('account_balance', '0').strip()
        account_status = request.form.get('account_status', 'Active').strip()

        if not all([full_name, father_name, cnic, phone_number, email, address, date_of_birth, account_number, account_type]):
            flash("All required fields must be filled out.", "danger")
            return render_template('add_customer.html', form_data=request.form)

        try:
            account_balance = Decimal(account_balance_str)
            if account_balance < 0:
                flash("Account balance cannot be negative.", "danger")
                return render_template('add_customer.html', form_data=request.form)
        except InvalidOperation:
            flash("Invalid account balance amount.", "danger")
            return render_template('add_customer.html', form_data=request.form)

        conn = None
        try:
            conn = get_db_connection()
            cur = conn.cursor()
            cur.execute("""
                INSERT INTO Customers (
                    Full_Name, Father_Name, CNIC, Phone_Number, Email, Address,
                    Date_Of_Birth, Account_Number, Account_Type, Account_Balance, Account_Status
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s);
            """, (
                full_name, father_name, cnic, phone_number, email, address,
                date_of_birth, account_number, account_type, account_balance, account_status
            ))
            conn.commit()
            flash("Customer registered successfully!", "success")
            return redirect(url_for('customers'))
        except psycopg2.IntegrityError:
            if conn:
                conn.rollback()
            flash("Duplicate record error: CNIC, Email, or Account Number already exists.", "danger")
            return render_template('add_customer.html', form_data=request.form)
        except Exception as e:
            if conn:
                conn.rollback()
            flash(f"Database error: {str(e)}", "danger")
            return render_template('add_customer.html', form_data=request.form)
        finally:
            if conn:
                conn.close()

    return render_template('add_customer.html', form_data={})


@app.route('/customers/edit/<int:customer_id>', methods=['GET', 'POST'])
def edit_customer(customer_id):
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()

        if request.method == 'POST':
            full_name = request.form.get('full_name', '').strip()
            father_name = request.form.get('father_name', '').strip()
            cnic = request.form.get('cnic', '').strip()
            phone_number = request.form.get('phone_number', '').strip()
            email = request.form.get('email', '').strip()
            address = request.form.get('address', '').strip()
            date_of_birth = request.form.get('date_of_birth', '').strip()
            account_number = request.form.get('account_number', '').strip()
            account_type = request.form.get('account_type', '').strip()
            account_balance_str = request.form.get('account_balance', '0').strip()
            account_status = request.form.get('account_status', 'Active').strip()

            if not all([full_name, father_name, cnic, phone_number, email, address, date_of_birth, account_number, account_type]):
                flash("All required fields must be filled out.", "danger")
                return redirect(url_for('edit_customer', customer_id=customer_id))

            try:
                account_balance = Decimal(account_balance_str)
                if account_balance < 0:
                    flash("Account balance cannot be negative.", "danger")
                    return redirect(url_for('edit_customer', customer_id=customer_id))
            except InvalidOperation:
                flash("Invalid account balance amount.", "danger")
                return redirect(url_for('edit_customer', customer_id=customer_id))

            try:
                cur.execute("""
                    UPDATE Customers
                    SET Full_Name = %s,
                        Father_Name = %s,
                        CNIC = %s,
                        Phone_Number = %s,
                        Email = %s,
                        Address = %s,
                        Date_Of_Birth = %s,
                        Account_Number = %s,
                        Account_Type = %s,
                        Account_Balance = %s,
                        Account_Status = %s
                    WHERE Customer_ID = %s;
                """, (
                    full_name, father_name, cnic, phone_number, email, address,
                    date_of_birth, account_number, account_type, account_balance,
                    account_status, customer_id
                ))
                conn.commit()
                flash("Customer information updated successfully!", "success")
                return redirect(url_for('customers'))
            except psycopg2.IntegrityError:
                conn.rollback()
                flash("Update failed: CNIC, Email, or Account Number belongs to another customer.", "danger")
                return redirect(url_for('edit_customer', customer_id=customer_id))

        cur.execute("SELECT * FROM Customers WHERE Customer_ID = %s;", (customer_id,))
        customer = cur.fetchone()
        if not customer:
            flash("Customer not found.", "warning")
            return redirect(url_for('customers'))
        return render_template('edit_customer.html', customer=customer)
    except Exception as e:
        flash(f"Error updating customer: {str(e)}", "danger")
        return redirect(url_for('customers'))
    finally:
        if conn:
            conn.close()


@app.route('/customers/delete/<int:customer_id>', methods=['POST'])
def delete_customer(customer_id):
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("DELETE FROM Customers WHERE Customer_ID = %s;", (customer_id,))
        conn.commit()
        flash("Customer and associated records deleted successfully.", "success")
    except Exception as e:
        if conn:
            conn.rollback()
        flash(f"Error deleting customer: {str(e)}", "danger")
    finally:
        if conn:
            conn.close()
    return redirect(url_for('customers'))


@app.route('/customers/<int:customer_id>')
def customer_details(customer_id):
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()

        cur.execute("SELECT * FROM Customers WHERE Customer_ID = %s;", (customer_id,))
        customer = cur.fetchone()
        if not customer:
            flash("Customer not found.", "warning")
            return redirect(url_for('customers'))

        cur.execute("SELECT * FROM ATM_Cards WHERE Customer_ID = %s ORDER BY Card_ID DESC;", (customer_id,))
        customer_cards = cur.fetchall()
        for card in customer_cards:
            card['Masked_Card'] = mask_card_number(card['card_last4'])

        cur.execute("""
            SELECT t.*, a.Card_Last4
            FROM Transactions t
            JOIN ATM_Cards a ON t.Card_ID = a.Card_ID
            WHERE t.Customer_ID = %s
            ORDER BY t.Transaction_Date DESC;
        """, (customer_id,))
        customer_transactions = cur.fetchall()
        for tx in customer_transactions:
            tx['Masked_Card'] = mask_card_number(tx['card_last4'])

        return render_template(
            'customer_details.html',
            customer=customer,
            cards=customer_cards,
            transactions=customer_transactions
        )
    except Exception as e:
        flash(f"Error loading customer details: {str(e)}", "danger")
        return redirect(url_for('customers'))
    finally:
        if conn:
            conn.close()


# =========================================================
# 3. ATM CARD MANAGEMENT ROUTES
# =========================================================
@app.route('/cards')
def cards():
    search_query = request.args.get('q', '').strip()
    search_field = request.args.get('field', 'all').strip()
    status_filter = request.args.get('status', '').strip()
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()

        sql = """
            SELECT a.*, c.Full_Name, c.Account_Number
            FROM ATM_Cards a
            JOIN Customers c ON a.Customer_ID = c.Customer_ID
            WHERE 1=1
        """
        params = []

        if status_filter:
            sql += " AND a.Card_Status = %s"
            params.append(status_filter)

        if search_query:
            if search_field == 'card_id' and search_query.isdigit():
                sql += " AND a.Card_ID = %s"
                params.append(int(search_query))
            elif search_field == 'customer_id' and search_query.isdigit():
                sql += " AND a.Customer_ID = %s"
                params.append(int(search_query))
            elif search_field == 'card_last4':
                cleaned_digits = ''.join(filter(str.isdigit, search_query))[-4:]
                sql += " AND a.Card_Last4 ILIKE %s"
                params.append(f"%{cleaned_digits}%")
            elif search_field == 'card_status':
                sql += " AND a.Card_Status ILIKE %s"
                params.append(f"%{search_query}%")
            else:
                cleaned_digits = ''.join(filter(str.isdigit, search_query))
                if search_query.isdigit():
                    sql += """
                        AND (a.Card_ID = %s
                             OR a.Customer_ID = %s
                             OR a.Card_Last4 ILIKE %s
                             OR c.Full_Name ILIKE %s)
                    """
                    params.extend([
                        int(search_query),
                        int(search_query),
                        f"%{cleaned_digits[-4:]}%",
                        f"%{search_query}%"
                    ])
                else:
                    sql += """
                        AND (a.Card_Last4 ILIKE %s
                             OR a.Card_Status ILIKE %s
                             OR c.Full_Name ILIKE %s)
                    """
                    params.extend([
                        f"%{cleaned_digits[-4:] if cleaned_digits else search_query}%",
                        f"%{search_query}%",
                        f"%{search_query}%"
                    ])

        sql += " ORDER BY a.Card_ID DESC;"
        cur.execute(sql, tuple(params))
        card_list = cur.fetchall()
        for card in card_list:
            card['Masked_Card'] = mask_card_number(card['card_last4'])

        return render_template(
            'cards.html',
            cards=card_list,
            search_query=search_query,
            search_field=search_field,
            status_filter=status_filter
        )
    except Exception as e:
        flash(f"Error retrieving ATM cards: {str(e)}", "danger")
        return render_template('cards.html', cards=[], search_query=search_query, search_field=search_field, status_filter=status_filter)
    finally:
        if conn:
            conn.close()


@app.route('/cards/add', methods=['GET', 'POST'])
def add_card():
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()

        cur.execute("SELECT Customer_ID, Full_Name, Account_Number, CNIC FROM Customers WHERE Account_Status = 'Active' ORDER BY Full_Name ASC;")
        active_customers = cur.fetchall()

        if request.method == 'POST':
            customer_id = request.form.get('customer_id', '').strip()
            raw_card_number = request.form.get('card_number', '').strip()
            card_type = request.form.get('card_type', '').strip()
            issue_date = request.form.get('issue_date', '').strip()
            expiry_date = request.form.get('expiry_date', '').strip()
            card_status = request.form.get('card_status', 'Active').strip()
            limit_str = request.form.get('daily_withdrawal_limit', '50000').strip()
            pin = request.form.get('pin', '').strip()

            if not all([customer_id, raw_card_number, card_type, issue_date, expiry_date, limit_str, pin]):
                flash("All fields are required to issue an ATM card.", "danger")
                return render_template('add_card.html', customers=active_customers, form_data=request.form)

            cleaned_card = validate_card_number(raw_card_number)
            if not cleaned_card:
                flash("Card Number must be exactly 16 numeric digits.", "danger")
                return render_template('add_card.html', customers=active_customers, form_data=request.form)

            if not validate_pin(pin):
                flash("PIN must be strictly 4 numeric digits.", "danger")
                return render_template('add_card.html', customers=active_customers, form_data=request.form)

            if expiry_date <= issue_date:
                flash("Expiry Date must be later than Issue Date.", "danger")
                return render_template('add_card.html', customers=active_customers, form_data=request.form)

            try:
                daily_limit = Decimal(limit_str)
                if daily_limit <= 0:
                    flash("Daily withdrawal limit must be greater than zero.", "danger")
                    return render_template('add_card.html', customers=active_customers, form_data=request.form)
            except InvalidOperation:
                flash("Invalid daily withdrawal limit.", "danger")
                return render_template('add_card.html', customers=active_customers, form_data=request.form)

            last4 = cleaned_card[-4:]
            hashed_card_number = generate_password_hash(cleaned_card)
            hashed_pin = generate_password_hash(pin)

            cur.execute("""
                INSERT INTO ATM_Cards (
                    Customer_ID, Card_Number, Card_Last4, Card_Type,
                    Issue_Date, Expiry_Date, Card_Status, Daily_Withdrawal_Limit, PIN
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s);
            """, (
                int(customer_id), hashed_card_number, last4, card_type,
                issue_date, expiry_date, card_status, daily_limit, hashed_pin
            ))
            conn.commit()
            flash(f"ATM Card ending in {last4} issued securely!", "success")
            return redirect(url_for('cards'))

        return render_template('add_card.html', customers=active_customers, form_data={})
    except Exception as e:
        if conn:
            conn.rollback()
        flash(f"Error issuing ATM card: {str(e)}", "danger")
        return render_template('add_card.html', customers=[], form_data=request.form)
    finally:
        if conn:
            conn.close()


@app.route('/cards/edit/<int:card_id>', methods=['GET', 'POST'])
def edit_card(card_id):
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()

        cur.execute("""
            SELECT a.*, c.Full_Name, c.Account_Number
            FROM ATM_Cards a
            JOIN Customers c ON a.Customer_ID = c.Customer_ID
            WHERE a.Card_ID = %s;
        """, (card_id,))
        card = cur.fetchone()

        if not card:
            flash("ATM Card not found.", "warning")
            return redirect(url_for('cards'))

        card['Masked_Card'] = mask_card_number(card['card_last4'])

        if request.method == 'POST':
            card_type = request.form.get('card_type', '').strip()
            issue_date = request.form.get('issue_date', '').strip()
            expiry_date = request.form.get('expiry_date', '').strip()
            card_status = request.form.get('card_status', '').strip()
            limit_str = request.form.get('daily_withdrawal_limit', '').strip()
            new_pin = request.form.get('new_pin', '').strip()

            if expiry_date <= issue_date:
                flash("Expiry Date must be later than Issue Date.", "danger")
                return render_template('edit_card.html', card=card)

            try:
                daily_limit = Decimal(limit_str)
                if daily_limit <= 0:
                    flash("Daily withdrawal limit must be greater than zero.", "danger")
                    return render_template('edit_card.html', card=card)
            except InvalidOperation:
                flash("Invalid daily withdrawal limit.", "danger")
                return render_template('edit_card.html', card=card)

            if new_pin:
                if not validate_pin(new_pin):
                    flash("New PIN must be strictly 4 numeric digits.", "danger")
                    return render_template('edit_card.html', card=card)
                hashed_pin = generate_password_hash(new_pin)
                cur.execute("""
                    UPDATE ATM_Cards
                    SET Card_Type = %s,
                        Issue_Date = %s,
                        Expiry_Date = %s,
                        Card_Status = %s,
                        Daily_Withdrawal_Limit = %s,
                        PIN = %s
                    WHERE Card_ID = %s;
                """, (card_type, issue_date, expiry_date, card_status, daily_limit, hashed_pin, card_id))
            else:
                cur.execute("""
                    UPDATE ATM_Cards
                    SET Card_Type = %s,
                        Issue_Date = %s,
                        Expiry_Date = %s,
                        Card_Status = %s,
                        Daily_Withdrawal_Limit = %s
                    WHERE Card_ID = %s;
                """, (card_type, issue_date, expiry_date, card_status, daily_limit, card_id))

            conn.commit()
            flash("ATM Card updated successfully!", "success")
            return redirect(url_for('cards'))

        return render_template('edit_card.html', card=card)
    except Exception as e:
        if conn:
            conn.rollback()
        flash(f"Error updating ATM card: {str(e)}", "danger")
        return redirect(url_for('cards'))
    finally:
        if conn:
            conn.close()


@app.route('/cards/toggle-status/<int:card_id>/<string:action>', methods=['POST'])
def toggle_card_status(card_id, action):
    if action not in ['activate', 'block']:
        flash("Invalid card action requested.", "danger")
        return redirect(url_for('cards'))

    new_status = 'Active' if action == 'activate' else 'Blocked'
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("UPDATE ATM_Cards SET Card_Status = %s WHERE Card_ID = %s;", (new_status, card_id))
        conn.commit()
        flash(f"ATM Card #{card_id} status changed to {new_status}.", "success")
    except Exception as e:
        if conn:
            conn.rollback()
        flash(f"Error updating card status: {str(e)}", "danger")
    finally:
        if conn:
            conn.close()
    return redirect(url_for('cards'))


@app.route('/cards/delete/<int:card_id>', methods=['POST'])
def delete_card(card_id):
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("DELETE FROM ATM_Cards WHERE Card_ID = %s;", (card_id,))
        conn.commit()
        flash("ATM Card record deleted successfully.", "success")
    except Exception as e:
        if conn:
            conn.rollback()
        flash(f"Error deleting ATM card: {str(e)}", "danger")
    finally:
        if conn:
            conn.close()
    return redirect(url_for('cards'))


@app.route('/cards/<int:card_id>')
def card_details(card_id):
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()

        cur.execute("""
            SELECT a.*, c.Full_Name, c.CNIC, c.Phone_Number, c.Account_Number, c.Account_Type, c.Account_Balance
            FROM ATM_Cards a
            JOIN Customers c ON a.Customer_ID = c.Customer_ID
            WHERE a.Card_ID = %s;
        """, (card_id,))
        card = cur.fetchone()

        if not card:
            flash("ATM Card not found.", "warning")
            return redirect(url_for('cards'))

        card['Masked_Card'] = mask_card_number(card['card_last4'])

        cur.execute("""
            SELECT * FROM Transactions
            WHERE Card_ID = %s
            ORDER BY Transaction_Date DESC;
        """, (card_id,))
        card_transactions = cur.fetchall()

        return render_template('card_details.html', card=card, transactions=card_transactions)
    except Exception as e:
        flash(f"Error loading card details: {str(e)}", "danger")
        return redirect(url_for('cards'))
    finally:
        if conn:
            conn.close()


# =========================================================
# 4. TRANSACTION MANAGEMENT ROUTES
# =========================================================
@app.route('/transactions')
def transactions():
    search_query = request.args.get('q', '').strip()
    tx_type = request.args.get('type', '').strip()
    date_from = request.args.get('date_from', '').strip()
    date_to = request.args.get('date_to', '').strip()
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()

        sql = """
            SELECT t.*, c.Full_Name, c.Account_Number, a.Card_Last4
            FROM Transactions t
            JOIN Customers c ON t.Customer_ID = c.Customer_ID
            JOIN ATM_Cards a ON t.Card_ID = a.Card_ID
            WHERE 1=1
        """
        params = []

        if tx_type:
            sql += " AND t.Transaction_Type = %s"
            params.append(tx_type)

        if date_from:
            sql += " AND DATE(t.Transaction_Date) >= %s"
            params.append(date_from)

        if date_to:
            sql += " AND DATE(t.Transaction_Date) <= %s"
            params.append(date_to)

        if search_query:
            if search_query.isdigit():
                sql += """
                    AND (t.Transaction_ID = %s
                         OR t.Customer_ID = %s
                         OR t.Card_ID = %s
                         OR a.Card_Last4 ILIKE %s
                         OR c.Full_Name ILIKE %s)
                """
                params.extend([
                    int(search_query),
                    int(search_query),
                    int(search_query),
                    f"%{search_query[-4:]}%",
                    f"%{search_query}%"
                ])
            else:
                sql += """
                    AND (c.Full_Name ILIKE %s
                         OR c.Account_Number ILIKE %s
                         OR t.Description ILIKE %s
                         OR t.Transaction_Status ILIKE %s)
                """
                params.extend([
                    f"%{search_query}%",
                    f"%{search_query}%",
                    f"%{search_query}%",
                    f"%{search_query}%"
                ])

        sql += " ORDER BY t.Transaction_Date DESC;"
        cur.execute(sql, tuple(params))
        tx_list = cur.fetchall()
        for tx in tx_list:
            tx['Masked_Card'] = mask_card_number(tx['card_last4'])

        return render_template(
            'transactions.html',
            transactions=tx_list,
            search_query=search_query,
            tx_type=tx_type,
            date_from=date_from,
            date_to=date_to
        )
    except Exception as e:
        flash(f"Error retrieving transactions: {str(e)}", "danger")
        return render_template('transactions.html', transactions=[], search_query=search_query, tx_type=tx_type, date_from=date_from, date_to=date_to)
    finally:
        if conn:
            conn.close()


@app.route('/transactions/add', methods=['GET', 'POST'])
def add_transaction():
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()

        cur.execute("""
            SELECT a.Card_ID, a.Customer_ID, a.Card_Last4, a.Card_Status, a.Daily_Withdrawal_Limit,
                   c.Full_Name, c.Account_Number, c.Account_Balance, c.Account_Status
            FROM ATM_Cards a
            JOIN Customers c ON a.Customer_ID = c.Customer_ID
            ORDER BY c.Full_Name ASC, a.Card_ID DESC;
        """)
        cards_with_customers = cur.fetchall()
        for item in cards_with_customers:
            item['Masked_Card'] = mask_card_number(item['card_last4'])

        if request.method == 'POST':
            card_id = request.form.get('card_id', '').strip()
            tx_type = request.form.get('transaction_type', '').strip()
            amount_str = request.form.get('transaction_amount', '0').strip()
            description = request.form.get('description', '').strip()

            if not card_id or not tx_type:
                flash("Please select an ATM card and a transaction type.", "danger")
                return render_template('add_transaction.html', cards=cards_with_customers, form_data=request.form)

            try:
                amount = Decimal(amount_str)
            except InvalidOperation:
                flash("Please enter a valid numeric amount.", "danger")
                return render_template('add_transaction.html', cards=cards_with_customers, form_data=request.form)

            if tx_type == 'Balance Inquiry':
                amount = Decimal('0.00')
            elif amount <= 0:
                flash("Transaction amount must be greater than zero for Withdrawals and Deposits.", "danger")
                return render_template('add_transaction.html', cards=cards_with_customers, form_data=request.form)

            # Verify card and customer eligibility
            cur.execute("""
                SELECT a.Card_ID, a.Customer_ID, a.Card_Status, a.Expiry_Date, a.Daily_Withdrawal_Limit,
                       c.Account_Balance, c.Account_Status
                FROM ATM_Cards a
                JOIN Customers c ON a.Customer_ID = c.Customer_ID
                WHERE a.Card_ID = %s;
            """, (int(card_id),))
            record = cur.fetchone()

            if not record:
                flash("Selected ATM Card does not exist.", "danger")
                return render_template('add_transaction.html', cards=cards_with_customers, form_data=request.form)

            if record['card_status'] != 'Active':
                flash(f"Operation denied: ATM Card is currently {record['card_status']}.", "danger")
                return render_template('add_transaction.html', cards=cards_with_customers, form_data=request.form)

            if record['account_status'] != 'Active':
                flash(f"Operation denied: Customer account is currently {record['account_status']}.", "danger")
                return render_template('add_transaction.html', cards=cards_with_customers, form_data=request.form)

            if record['expiry_date'] < datetime.now().date():
                flash("Operation denied: This ATM Card has expired.", "danger")
                return render_template('add_transaction.html', cards=cards_with_customers, form_data=request.form)

            current_balance = Decimal(str(record['account_balance']))
            daily_limit = Decimal(str(record['daily_withdrawal_limit']))

            if tx_type == 'Withdrawal':
                if amount > daily_limit:
                    flash(f"Withdrawal denied: Amount exceeds daily card limit of {daily_limit:,.2f}.", "danger")
                    return render_template('add_transaction.html', cards=cards_with_customers, form_data=request.form)

                if amount > current_balance:
                    flash(f"Withdrawal denied: Insufficient account balance ({current_balance:,.2f}).", "danger")
                    return render_template('add_transaction.html', cards=cards_with_customers, form_data=request.form)

                new_balance = current_balance - amount
                cur.execute("UPDATE Customers SET Account_Balance = %s WHERE Customer_ID = %s;", (new_balance, record['customer_id']))

            elif tx_type == 'Deposit':
                new_balance = current_balance + amount
                cur.execute("UPDATE Customers SET Account_Balance = %s WHERE Customer_ID = %s;", (new_balance, record['customer_id']))

            if not description:
                description = f"ATM {tx_type} processed via Admin Terminal"

            cur.execute("""
                INSERT INTO Transactions (
                    Customer_ID, Card_ID, Transaction_Type, Transaction_Amount,
                    Transaction_Status, Description
                )
                VALUES (%s, %s, %s, %s, 'Completed', %s);
            """, (record['customer_id'], record['card_id'], tx_type, amount, description))

            conn.commit()
            flash(f"{tx_type} transaction recorded successfully!", "success")
            return redirect(url_for('transactions'))

        return render_template('add_transaction.html', cards=cards_with_customers, form_data={})
    except Exception as e:
        if conn:
            conn.rollback()
        flash(f"Transaction error: {str(e)}", "danger")
        return render_template('add_transaction.html', cards=[], form_data=request.form)
    finally:
        if conn:
            conn.close()


@app.route('/transactions/<int:transaction_id>')
def transaction_details(transaction_id):
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()

        cur.execute("""
            SELECT t.*, c.Full_Name, c.CNIC, c.Phone_Number, c.Account_Number, c.Account_Type, c.Account_Balance,
                   a.Card_Last4, a.Card_Type, a.Card_Status
            FROM Transactions t
            JOIN Customers c ON t.Customer_ID = c.Customer_ID
            JOIN ATM_Cards a ON t.Card_ID = a.Card_ID
            WHERE t.Transaction_ID = %s;
        """, (transaction_id,))
        tx = cur.fetchone()

        if not tx:
            flash("Transaction record not found.", "warning")
            return redirect(url_for('transactions'))

        tx['Masked_Card'] = mask_card_number(tx['card_last4'])
        return render_template('transaction_details.html', tx=tx)
    except Exception as e:
        flash(f"Error loading transaction details: {str(e)}", "danger")
        return redirect(url_for('transactions'))
    finally:
        if conn:
            conn.close()


if __name__ == '__main__':
    app.run(debug=True)