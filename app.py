# app.py
# --- DEBUG: CONFIRMING APP.PY LOAD ---
print("--- app.py LOADED: Version with 'manage_users' endpoint ---")
# --- END DEBUG ---

import os
import csv
import pandas as pd
import psycopg2
import psycopg2.extras # For DictCursor
import datetime
import re # For regular expressions to extract numbers from Risk Number
from io import BytesIO

from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, session, has_request_context, make_response

# has_request_context is important to check if we are in a request context
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps

# Import the license generator module
from license_generator import generate_license_hash

# --- Configuration ---
app = Flask(__name__)
app.config['SECRET_KEY'] = 'your_super_secret_key_here_replace_this' # Change this for production!
app.config['UPLOAD_FOLDER'] = 'uploads'
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024 # 16 MB max upload size
app.port = 5006 # Application will run on port 5006

# Database connection configuration
DB_CONFIG = {
    'host': 'localhost',
    'database': 'ERM_DB',
    'user': 'postgres', # Default PostgreSQL user, change if yours is different
    'password': 'vicit',
    'port': '5432'
}

# Secret key for license hash generation and validation
# !!! IMPORTANT: This MUST match the key used in license_generator.py !!!
LICENSE_SECRET_KEY = "your_super_secret_license_key_replace_this_too"

# Ensure the upload folder exists
if not os.path.exists(app.config['UPLOAD_FOLDER']):
    os.makedirs(app.config['UPLOAD_FOLDER'])

# --- Flask-Login Setup ---
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login' # Redirect to login page if not authenticated

class User(UserMixin):
    def __init__(self, id, username, password_hash, role):
        self.id = id
        self.username = username
        self.password_hash = password_hash
        self.role = role

    @staticmethod
    def get(user_id):
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("SELECT id, username, password_hash, role FROM users WHERE id = %s", (user_id,))
        user_data = cur.fetchone()
        cur.close()
        conn.close()
        if user_data:
            return User(user_data[0], user_data[1], user_data[2], user_data[3])
        return None

    @staticmethod
    def find_by_username(username):
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("SELECT id, username, password_hash, role FROM users WHERE username = %s", (username,))
        user_data = cur.fetchone()
        cur.close()
        conn.close()
        if user_data:
            return User(user_data[0], user_data[1], user_data[2], user_data[3])
        return None

@login_manager.user_loader
def load_user(user_id):
    return User.get(user_id)

# --- Role-based Access Control (RBAC) Decorators ---
def role_required(roles):
    """
    Decorator to restrict access to routes based on user roles.
    `roles` can be a single role string or a list/tuple of role strings.
    """
    if not isinstance(roles, (list, tuple)):
        roles = [roles]

    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if not current_user.is_authenticated:
                flash('Please log in to access this page.', 'warning')
                return redirect(url_for('login'))
            if current_user.role not in roles:
                flash('You do not have permission to access this page.', 'danger')
                return redirect(url_for('dashboard')) # Or any other appropriate redirect
            return f(*args, **kwargs)
        return decorated_function
    return decorator

# --- Database Functions ---
def get_db_connection():
    """Establishes a connection to the PostgreSQL database."""
    try:
        conn = psycopg2.connect(**DB_CONFIG)
        return conn
    except psycopg2.Error as e:
        print(f"Database connection error: {e}")
        # Removed flash here as it's outside request context on app startup
        return None

def init_db():
    """Initializes the database tables (users, risk_items, and audit_trail)."""
    conn = get_db_connection()
    if conn is None:
        print("Could not connect to database for initialization. Please check DB_CONFIG.")
        return

    cur = conn.cursor()
    try:
        # Create users table with new license-related columns
        cur.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id SERIAL PRIMARY KEY,
                username VARCHAR(80) UNIQUE NOT NULL,
                password_hash VARCHAR(120) NOT NULL,
                role VARCHAR(20) NOT NULL DEFAULT 'VIEWER',
                expiry_date DATE,           -- New column for license expiry
                transaction_limit INTEGER   -- New column for license transaction limit
            );
        """)
        
        # Create audit trail table for compliance tracking
        cur.execute("""
            CREATE TABLE IF NOT EXISTS audit_trail (
                id SERIAL PRIMARY KEY,
                timestamp TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
                user_id INTEGER REFERENCES users(id),
                username VARCHAR(80),
                action VARCHAR(50) NOT NULL,
                entity_type VARCHAR(50) NOT NULL,
                entity_id INTEGER,
                entity_identifier VARCHAR(255),
                old_values JSONB,
                new_values JSONB,
                ip_address INET,
                user_agent TEXT,
                session_id VARCHAR(255),
                details TEXT
            );
        """)
        
        # Create index on audit trail for performance
        cur.execute("CREATE INDEX IF NOT EXISTS idx_audit_timestamp ON audit_trail(timestamp DESC);")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_audit_user ON audit_trail(user_id, username);")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_audit_entity ON audit_trail(entity_type, entity_id);")
        # Create risk_items table with the new column names from the image
        # Updated "Risk Discription" to "Risk Description" and added "Secondary Risk Owner"
        cur.execute("""
            CREATE TABLE IF NOT EXISTS risk_items (
                id SERIAL PRIMARY KEY,
                "Risk Number" VARCHAR(255) UNIQUE,
                "ISP Pillar" VARCHAR(255),
                "Goal" TEXT,
                "Risk Name" VARCHAR(255),
                "Due Date" DATE,
                "Status" VARCHAR(50),
                "Risk Description" TEXT,
                "Root Cause" TEXT,
                "Consequences" TEXT,
                "Risk Category (As per the approved RAT)" VARCHAR(255),
                "Impact" INTEGER,
                "Likelihood" INTEGER,
                "Inherent Exposure" INTEGER,
                "Inherent Rating" VARCHAR(50),
                "Control Effectiveness: How effective is the control in addressi" VARCHAR(50),
                "Residual Exposure (New)" VARCHAR(50),
                "Risk Owner" VARCHAR(255),
                "Secondary Risk Owner" VARCHAR(255), -- New column for secondary owner
                "Current Controls (What mechanism do we have in place to ensure the achievement of objectives?)" TEXT,
                "Type of Control (Preventative/Detective)" VARCHAR(50),
                "Control Frequency" VARCHAR(50),
                "Key Risk Indicator (KRI)" TEXT,
                "Action plan to further improve the Controls and Mitigate the Risk" TEXT,
                "Action Owner" VARCHAR(255),
                "Progress" INTEGER CHECK ("Progress" >= 0 AND "Progress" <= 100),
                "Status Update Term1" TEXT,
                "Status Update Term2" TEXT,
                "Status Update Term3" TEXT,
                "Status Update Term4" TEXT
            );
        """)
        # Add Progress column to existing risk_items table if it doesn't exist
        cur.execute("""
            ALTER TABLE risk_items 
            ADD COLUMN IF NOT EXISTS "Progress" INTEGER CHECK ("Progress" >= 0 AND "Progress" <= 100);
        """)
        
        # New table for granular risk access
        cur.execute("""
            CREATE TABLE IF NOT EXISTS risk_access (
                id SERIAL PRIMARY KEY,
                risk_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                permission_level VARCHAR(10) NOT NULL, -- 'VIEWER' or 'EDITOR'
                UNIQUE (risk_id, user_id), -- A user can only have one explicit permission per risk
                FOREIGN KEY (risk_id) REFERENCES risk_items(id) ON DELETE CASCADE,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );
        """)


        # Add a default admin user if not exists
        cur.execute("SELECT id FROM users WHERE username = 'admin'")
        if cur.fetchone() is None:
            admin_password_hash = generate_password_hash('adminpass') # Default admin password
            cur.execute(
                "INSERT INTO users (username, password_hash, role) VALUES (%s, %s, %s)",
                ('admin', admin_password_hash, 'ADMINISTRATOR')
            )
            print("Default admin user created: username='admin', password='adminpass'")

        # Add a special 'License' user if not exists
        cur.execute("SELECT id FROM users WHERE username = 'License'")
        if cur.fetchone() is None:
            # For the 'License' user, password_hash will store the actual license hash
            # expiry_date and transaction_limit will store the license parameters
            cur.execute(
                "INSERT INTO users (username, password_hash, role, expiry_date, transaction_limit) VALUES (%s, %s, %s, %s, %s)",
                ('License', '', 'LICENSE_MANAGER', None, 0) # Initially blank license
            )
            print("Special 'License' user created.")

        conn.commit()
    except psycopg2.Error as e:
        conn.rollback()
        print(f"Database initialization error: {e}")
        # Removed flash here as it's outside request context on app startup
    finally:
        cur.close()
        conn.close()

def get_next_risk_number():
    """Fetches the highest numeric part of 'Risk Number' and returns it + 1."""
    conn = get_db_connection()
    if conn is None: return "1" # Default to 1 if no DB connection

    cur = conn.cursor()
    try:
        cur.execute('SELECT "Risk Number" FROM risk_items WHERE "Risk Number" IS NOT NULL;')
        risk_numbers = cur.fetchall()
        max_num = 0
        for rn_tuple in risk_numbers:
            rn_str = rn_tuple[0]
            # Extract all numbers from the string
            numbers = re.findall(r'\d+', rn_str)
            if numbers:
                # Take the last number found, convert to int, and compare
                try:
                    num = int(numbers[-1])
                    if num > max_num:
                        max_num = num
                except ValueError:
                    continue # Skip if conversion fails

        return str(max_num + 1)
    except Exception as e:
        print(f"Error getting next risk number: {e}")
        return "1" # Fallback to 1 on error
    finally:
        cur.close()
        conn.close()


def calculate_inherent_rating(exposure):
    """Calculates Inherent Rating based on Inherent Exposure."""
    if exposure is None:
        return None
    if 16 <= exposure <= 25:
        return "Extreme"
    elif 10 <= exposure <= 15:
        return "High"
    elif 5 <= exposure <= 9:
        return "Medium"
    elif 1 <= exposure <= 4:
        return "Low"

def calculate_residual_exposure(inherent_rating, control_effectiveness):
    """Calculates Residual Exposure based on Inherent Rating and Control Effectiveness."""
    # Ensure inputs are strings and stripped of whitespace
    inherent_rating = str(inherent_rating).strip() if inherent_rating is not None else None
    control_effectiveness = str(control_effectiveness).strip() if control_effectiveness is not None else None

    if not inherent_rating or not control_effectiveness:
        return None

    # Define the mapping for Residual Exposure
    mapping = {
        "Low": {
            "Unsatisfactory": "Priority 2", "Weak": "Priority 3", "Satisfactory": "Priority 3",
            "Good": "Priority 4", "Very Good": "Priority 5"
        },
        "Medium": {
            "Unsatisfactory": "Priority 1", "Weak": "Priority 2", "Satisfactory": "Priority 3",
            "Good": "Priority 3", "Very Good": "Priority 4"
        },
        "High": {
            "Unsatisfactory": "Priority 1", "Weak": "Priority 1", "Satisfactory": "Priority 2",
            "Good": "Priority 2", "Very Good": "Priority 3"
        },
        "Extreme": {
            "Unsatisfactory": "Priority 1", "Weak": "Priority 1", "Satisfactory": "Priority 1",
            "Good": "Priority 2", "Very Good": "Priority 2"
        }
    }
    return mapping.get(inherent_rating, {}).get(control_effectiveness, None)


def clear_and_import_risks(file_path, is_initial_import=False):
    """
    Clears the risk_items table and imports data from a CSV or XLSX file.
    Assumes the file has a header row matching the table columns.
    `is_initial_import` is a flag to suppress flash messages if called during app startup.
    """
    conn = get_db_connection()
    if conn is None:
        if not is_initial_import and has_request_context():
            flash("Database connection failed for import.", 'danger')
        return False

    cur = conn.cursor()
    file_extension = None # Initialize file_extension
    try:
        # Determine file type and read accordingly
        file_extension = file_path.rsplit('.', 1)[1].lower()
        if file_path.endswith('.csv'):
            df = pd.read_csv(file_path)
        elif file_path.endswith('.xlsx'):
            df = pd.read_excel(file_path)
        else:
            if not is_initial_import and has_request_context():
                flash("Unsupported file type. Please provide a CSV or XLSX file.", 'danger')
            raise ValueError("Unsupported file type. Please provide a CSV or XLSX file.")

        # Clear existing data
        cur.execute("DELETE FROM risk_items;")
        print("Existing risk_items data cleared.")

        # Get the actual column names from the database
        cur.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'risk_items' AND table_schema = 'public' ORDER BY ordinal_position;")
        db_column_names = [col[0] for col in cur.fetchall() if col[0].lower() != 'id'] # Exclude 'id'

        # Rename 'Risk Discription' to 'Risk Description' in DataFrame if it exists
        if 'Risk Discription' in df.columns and 'Risk Description' not in df.columns:
            df.rename(columns={'Risk Discription': 'Risk Description'}, inplace=True)

        # Filter DataFrame columns to match database columns and ensure order
        common_columns = [col for col in db_column_names if col in df.columns]
        df_filtered = df[common_columns]

        # Add "Inherent Exposure", "Inherent Rating", "Residual Exposure (New)" if not already in common_columns
        # These will be calculated during import
        if "Inherent Exposure" not in common_columns: common_columns.append("Inherent Exposure")
        if "Inherent Rating" not in common_columns: common_columns.append("Inherent Rating")
        if "Residual Exposure (New)" not in common_columns: common_columns.append("Residual Exposure (New)")
        # Ensure Secondary Risk Owner is handled during import if present in file, otherwise default to None
        if "Secondary Risk Owner" not in common_columns: common_columns.append("Secondary Risk Owner")


        placeholders = ', '.join(['%s'] * len(common_columns))
        insert_query = f"INSERT INTO risk_items ({', '.join([f'"{c}"' for c in common_columns])}) VALUES ({placeholders})"

        # Iterate over DataFrame rows and insert into DB
        for index, row in df_filtered.iterrows():
            row_data = []
            row_dict = row.to_dict() # Convert row to dict for easier access

            # Extract Impact and Likelihood, convert to int
            impact = int(row_dict.get('Impact')) if pd.notna(row_dict.get('Impact')) else None
            likelihood = int(row_dict.get('Likelihood')) if pd.notna(row_dict.get('Likelihood')) else None

            # Calculate Inherent Exposure and Rating
            inherent_exposure = (impact * likelihood) if impact is not None and likelihood is not None else None
            inherent_rating = calculate_inherent_rating(inherent_exposure)

            # Get Control Effectiveness for Residual Exposure calculation
            control_effectiveness = row_dict.get("Control Effectiveness: How effective is the control in addressi") # Updated column name
            # Strip whitespace for robust matching
            if control_effectiveness is not None:
                control_effectiveness = str(control_effectiveness).strip()

            residual_exposure = calculate_residual_exposure(inherent_rating, control_effectiveness)

            print(f"DEBUG (Import): Risk Number: {row_dict.get('Risk Number')}, Impact: {impact}, Likelihood: {likelihood}, Inherent Exposure: {inherent_exposure}, Inherent Rating: {inherent_rating}, Control Effectiveness: '{control_effectiveness}', Residual Exposure: '{residual_exposure}'")


            for col in common_columns:
                value = row_dict.get(col) # Use .get() for robustness

                if col == "Due Date" and pd.notna(value):
                    try:
                        value = pd.to_datetime(value).strftime('%Y-%m-%d')
                    except ValueError:
                        value = None
                elif col == "Impact" or col == "Likelihood":
                    value = int(value) if pd.notna(value) else None
                elif col == "Inherent Exposure":
                    value = inherent_exposure
                elif col == "Inherent Rating":
                    value = inherent_rating
                elif col == "Residual Exposure (New)":
                    value = residual_exposure
                elif pd.isna(value):
                    value = None
                row_data.append(value)

            cur.execute(insert_query, tuple(row_data))

        conn.commit()
        if not is_initial_import and has_request_context():
            flash(f"Successfully imported {len(df_filtered)} risk items from {file_extension.upper()} file!", 'success')
        print(f"Successfully imported {len(df_filtered)} risk items from {file_path}")
        return True
    except Exception as e:
        conn.rollback()
        print(f"Error importing risks: {e}")
        if not is_initial_import and has_request_context():
            display_file_ext = file_extension if file_extension is not None else 'file'
            flash(f"Error importing risks from {display_file_ext.upper()}: {e}", 'danger')
        return False
    finally:
        cur.close()
        conn.close()

def append_import_risks(file_path):
    """
    Appends data from a CSV or XLSX file to the existing risk_items table.
    Calculates derived fields.
    """
    conn = get_db_connection()
    if conn is None:
        if has_request_context():
            flash("Database connection failed for append import.", 'danger')
        return False

    cur = conn.cursor()
    file_extension = None # Initialize file_extension
    try:
        # Determine file type and read accordingly
        file_extension = file_path.rsplit('.', 1)[1].lower()
        if file_path.endswith('.csv'):
            df = pd.read_csv(file_path)
        elif file_path.endswith('.xlsx'):
            df = pd.read_excel(file_path)
        else:
            if has_request_context():
                flash("Unsupported file type. Please provide a CSV or XLSX file.", 'danger')
            raise ValueError("Unsupported file type. Please provide a CSV or XLSX file.")

        # Get the actual column names from the database
        cur.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'risk_items' AND table_schema = 'public' ORDER BY ordinal_position;")
        db_column_names = [col[0] for col in cur.fetchall() if col[0].lower() != 'id'] # Exclude 'id'

        # Rename 'Risk Discription' to 'Risk Description' in DataFrame if it exists
        if 'Risk Discription' in df.columns and 'Risk Description' not in df.columns:
            df.rename(columns={'Risk Discription': 'Risk Description'}, inplace=True)

        # Filter DataFrame columns to match database columns and ensure order
        common_columns = [col for col in db_column_names if col in df.columns]
        df_filtered = df[common_columns]

        # Add "Inherent Exposure", "Inherent Rating", "Residual Exposure (New)" if not already in common_columns
        if "Inherent Exposure" not in common_columns: common_columns.append("Inherent Exposure")
        if "Inherent Rating" not in common_columns: common_columns.append("Inherent Rating")
        if "Residual Exposure (New)" not in common_columns: common_columns.append("Residual Exposure (New)")
        if "Secondary Risk Owner" not in common_columns: common_columns.append("Secondary Risk Owner")


        placeholders = ', '.join(['%s'] * len(common_columns))
        insert_query = f"INSERT INTO risk_items ({', '.join([f'"{c}"' for c in common_columns])}) VALUES ({placeholders})"

        inserted_count = 0
        for index, row in df_filtered.iterrows():
            row_data = []
            row_dict = row.to_dict()

            # Check if Risk Number already exists (for "append" logic)
            risk_number = row_dict.get("Risk Number")
            if risk_number:
                cur.execute('SELECT id FROM risk_items WHERE "Risk Number" = %s;', (risk_number,))
                if cur.fetchone():
                    print(f"Skipping existing Risk Number: {risk_number} during append import.")
                    continue # Skip if risk number already exists

            # Calculate derived fields
            impact = int(row_dict.get('Impact')) if pd.notna(row_dict.get('Impact')) else None
            likelihood = int(row_dict.get('Likelihood')) if pd.notna(row_dict.get('Likelihood')) else None
            inherent_exposure = (impact * likelihood) if impact is not None and likelihood is not None else None
            inherent_rating = calculate_inherent_rating(inherent_exposure)
            control_effectiveness = row_dict.get("Control Effectiveness: How effective is the control in addressi")
            if control_effectiveness is not None:
                control_effectiveness = str(control_effectiveness).strip()
            residual_exposure = calculate_residual_exposure(inherent_rating, control_effectiveness)

            for col in common_columns:
                value = row_dict.get(col)

                if col == "Due Date" and pd.notna(value):
                    try:
                        value = pd.to_datetime(value).strftime('%Y-%m-%d')
                    except ValueError:
                        value = None
                elif col == "Impact" or col == "Likelihood":
                    value = int(value) if pd.notna(value) else None
                elif col == "Inherent Exposure":
                    value = inherent_exposure
                elif col == "Inherent Rating":
                    value = inherent_rating
                elif col == "Residual Exposure (New)":
                    value = residual_exposure
                elif pd.isna(value):
                    value = None
                row_data.append(value)

            cur.execute(insert_query, tuple(row_data))
            inserted_count += 1

        conn.commit()
        if has_request_context():
            flash(f"Successfully appended {inserted_count} new risk items from {file_extension.upper()} file!", 'success')
        print(f"Successfully appended {inserted_count} new risk items from {file_path}")
        return True
    except Exception as e:
        conn.rollback()
        print(f"Error appending risks: {e}")
        if has_request_context():
            display_file_ext = file_extension if file_extension is not None else 'file'
            flash(f"Error appending risks from {display_file_ext.upper()}: {e}", 'danger')
        return False
    finally:
        cur.close()
        conn.close()


# --- License Validation Function ---
def log_audit_trail(action, entity_type, entity_id=None, entity_identifier=None, old_values=None, new_values=None, details=None):
    """
    Log an action to the audit trail for compliance tracking
    """
    try:
        conn = get_db_connection()
        if conn is None:
            print("Audit logging: DB connection failed.")
            return False
        
        cur = conn.cursor()
        
        # Get user information
        user_id = current_user.id if current_user.is_authenticated else None
        username = current_user.username if current_user.is_authenticated else 'System'
        
        # Get request information if available
        ip_address = None
        user_agent = None
        session_id = None
        
        if has_request_context():
            ip_address = request.remote_addr
            user_agent = request.headers.get('User-Agent')
            session_id = session.get('_id') if session else None
        
        # Convert values to JSON if they are dictionaries
        import json
        old_values_json = json.dumps(old_values) if old_values else None
        new_values_json = json.dumps(new_values) if new_values else None
        
        cur.execute("""
            INSERT INTO audit_trail 
            (user_id, username, action, entity_type, entity_id, entity_identifier, 
             old_values, new_values, ip_address, user_agent, session_id, details)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (
            user_id, username, action, entity_type, entity_id, entity_identifier,
            old_values_json, new_values_json, ip_address, user_agent, session_id, details
        ))
        
        conn.commit()
        return True
        
    except Exception as e:
        print(f"Error logging audit trail: {e}")
        if 'conn' in locals():
            conn.rollback()
        return False
    finally:
        if 'cur' in locals():
            cur.close()
        if 'conn' in locals():
            conn.close()

def validate_license():
    """
    Validates the application license based on the 'License' user's data.
    Checks expiry date and hash integrity.
    """
    conn = get_db_connection()
    if conn is None:
        print("License validation: DB connection failed.")
        return False # Cannot validate without DB

    cur = conn.cursor(cursor_factory=psycopg2.extras.DictCursor)
    try:
        cur.execute("SELECT password_hash, expiry_date, transaction_limit FROM users WHERE username = 'License';")
        license_data = cur.fetchone()

        if not license_data:
            print("License validation: 'License' user not found.")
            return False # License user not configured

        stored_hash = license_data['password_hash']
        expiry_date = license_data['expiry_date']
        transaction_limit = license_data['transaction_limit']

        if not stored_hash or not expiry_date or transaction_limit is None:
            print("License validation: Incomplete license data.")
            return False # License data incomplete

        # Check expiry date
        if expiry_date < datetime.date.today():
            print(f"License validation: Expired on {expiry_date}.")
            return False # License expired

        # Check transaction limit (assuming 0 means unlimited, or a specific minimum)
        # For simplicity, we'll assume a positive limit means valid, if you need to track usage,
        # you'd decrement this and check against 0.
        if transaction_limit <= 0:
            print("License validation: Transaction limit is zero or negative.")
            return False # Invalid transaction limit (or effectively no license)

        # Generate expected hash using the same logic as license_generator.py
        expected_hash = generate_license_hash(expiry_date.strftime('%Y-%m-%d'), transaction_limit, LICENSE_SECRET_KEY)

        if stored_hash != expected_hash:
            print("License validation: Hash mismatch.")
            return False # Hash mismatch

        print("License validation: License is valid.")
        return True # License is valid

    except Exception as e:
        print(f"License validation error: {e}")
        return False
    finally:
        cur.close()
        conn.close()


# --- CRUD Database Functions ---

def get_risk_by_id(risk_id):
    """
    Fetches a single risk by its ID, returning as a dictionary.
    Includes authorization check for non-ADMINISTRATOR roles.
    """
    conn = get_db_connection()
    if conn is None: return None
    cur = conn.cursor(cursor_factory=psycopg2.extras.DictCursor) # Use DictCursor to get dicts
    try:
        cur.execute('SELECT ri.*, ra.permission_level FROM risk_items ri LEFT JOIN risk_access ra ON ri.id = ra.risk_id AND ra.user_id = %s WHERE ri.id = %s', (current_user.id, risk_id))
        risk_data = cur.fetchone()

        if risk_data:
            risk_dict = dict(risk_data)
            for key, value in risk_dict.items():
                if isinstance(value, (datetime.date, datetime.datetime, pd.Timestamp)) and pd.notna(value):
                    risk_dict[key] = value.strftime('%Y-%m-%d')

            # Determine effective permission level for the current user on this specific risk
            effective_permission = None
            if current_user.role == 'ADMINISTRATOR':
                effective_permission = 'EDITOR' # Admins always have full control
            elif current_user.username == risk_dict.get('Risk Owner') or \
                 current_user.username == risk_dict.get('Secondary Risk Owner'):
                effective_permission = 'EDITOR' # Owners always have full control

            # Check explicit access from risk_access table
            explicit_permission = risk_dict.get('permission_level') # This comes from the LEFT JOIN
            if explicit_permission:
                if explicit_permission == 'EDITOR':
                    effective_permission = 'EDITOR'
                elif explicit_permission == 'VIEWER' and effective_permission != 'EDITOR':
                    # Only set to VIEWER if not already EDITOR (from role or ownership)
                    effective_permission = 'VIEWER'
            
            # If no explicit or ownership-based permission, default to VIEWER if user's role is VIEWER
            if not effective_permission and current_user.role == 'VIEWER':
                effective_permission = 'VIEWER'


            # Now, check if the current user has *any* effective permission to view this risk
            if effective_permission:
                # For editing/deleting, check if effective_permission is 'EDITOR'
                # For viewing, any effective_permission is enough
                risk_dict['can_edit_delete'] = (effective_permission == 'EDITOR')
                return risk_dict
            else:
                # Not authorized to view this specific risk at all
                if has_request_context():
                    flash("You are not authorized to view or edit this risk.", 'danger')
                return None
        return None # Risk not found
    except Exception as e:
        print(f"Error fetching risk by ID: {e}")
        return None
    finally:
        cur.close()
        conn.close()

def validate_risk_data(data, is_update=False):
    """Enhanced validation function for risk data integrity"""
    errors = []
    
    # Required field validation
    required_fields = ['Risk Name', 'Risk Description', 'Risk Owner']
    for field in required_fields:
        if not data.get(field) or str(data.get(field)).strip() == '':
            errors.append(f"{field} is required.")
    
    # Impact and Likelihood validation
    try:
        impact = int(data.get('Impact')) if data.get('Impact') else None
        likelihood = int(data.get('Likelihood')) if data.get('Likelihood') else None
        
        if impact is not None and not (1 <= impact <= 5):
            errors.append("Impact must be between 1 and 5.")
        if likelihood is not None and not (1 <= likelihood <= 5):
            errors.append("Likelihood must be between 1 and 5.")
            
        # Validate that both Impact and Likelihood are provided together
        if (impact is not None and likelihood is None) or (impact is None and likelihood is not None):
            errors.append("Both Impact and Likelihood must be provided together.")
            
    except (ValueError, TypeError):
        errors.append("Impact and Likelihood must be valid numbers.")
    
    # Progress validation
    progress = data.get('Progress')
    if progress is not None:
        try:
            progress_val = int(progress)
            if not (0 <= progress_val <= 100):
                errors.append("Progress must be between 0 and 100.")
        except (ValueError, TypeError):
            errors.append("Progress must be a valid number.")
    
    # Due Date validation
    due_date = data.get('Due Date')
    if due_date:
        try:
            pd.to_datetime(due_date)
        except ValueError:
            errors.append("Due Date must be in a valid date format.")
    
    # Risk Number validation (must be unique)
    risk_number = data.get('Risk Number')
    if risk_number and risk_number.strip():
        conn = get_db_connection()
        if conn:
            cur = conn.cursor()
            try:
                if is_update and data.get('id'):
                    cur.execute('SELECT id FROM risk_items WHERE "Risk Number" = %s AND id != %s', (risk_number.strip(), data.get('id')))
                else:
                    cur.execute('SELECT id FROM risk_items WHERE "Risk Number" = %s', (risk_number.strip(),))
                
                if cur.fetchone():
                    errors.append(f"Risk Number '{risk_number}' already exists. Please use a unique risk number.")
            finally:
                cur.close()
                conn.close()
    
    # Control Effectiveness validation
    control_eff = data.get('Control Effectiveness: How effective is the control in addressi')
    if control_eff and control_eff not in ['Very Good', 'Good', 'Satisfactory', 'Weak', 'Unsatisfactory']:
        errors.append("Control Effectiveness must be one of: Very Good, Good, Satisfactory, Weak, or Unsatisfactory.")
    
    # Status validation
    status = data.get('Status')
    valid_statuses = ['Open', 'In Progress', 'Under Review', 'Closed', 'On Hold', 'Cancelled']
    if status and status not in valid_statuses:
        errors.append(f"Status must be one of: {', '.join(valid_statuses)}.")
    
    return errors

def add_risk(data):
    """Inserts a new risk into the risk_items table with enhanced validation."""
    conn = get_db_connection()
    if conn is None: return False
    cur = conn.cursor()
    try:
        # Enhanced validation
        validation_errors = validate_risk_data(data, is_update=False)
        if validation_errors:
            if has_request_context():
                for error in validation_errors:
                    flash(error, 'danger')
            return False
        
        # Extract validated values
        try:
            impact = int(data.get('Impact')) if data.get('Impact') else None
            likelihood = int(data.get('Likelihood')) if data.get('Likelihood') else None
        except (ValueError, TypeError) as e:
            if has_request_context():
                flash(f"Invalid Impact or Likelihood value: {e}", 'danger')
            return False

        # Calculate Inherent Exposure and Rating
        inherent_exposure = (impact * likelihood) if impact is not None and likelihood is not None else None
        inherent_rating = calculate_inherent_rating(inherent_exposure)

        # Get Control Effectiveness for Residual Exposure calculation
        control_effectiveness = data.get("Control Effectiveness: How effective is the control in addressi") # Updated column name
        # Strip whitespace for robust matching
        if control_effectiveness is not None:
            control_effectiveness = str(control_effectiveness).strip()

        residual_exposure = calculate_residual_exposure(inherent_rating, control_effectiveness)

        print(f"DEBUG (Add): Impact: {impact}, Likelihood: {likelihood}, Inherent Exposure: {inherent_exposure}, Inherent Rating: {inherent_rating}, Control Effectiveness: '{control_effectiveness}', Residual Exposure: '{residual_exposure}'")


        # Prepare data for insertion, including calculated fields
        insert_data = {}
        for col in data.keys():
            if col.lower() != 'id':
                insert_data[col] = data[col]

        # Explicitly set calculated fields in insert_data
        insert_data["Impact"] = impact
        insert_data["Likelihood"] = likelihood
        insert_data["Inherent Exposure"] = inherent_exposure
        insert_data["Inherent Rating"] = inherent_rating
        insert_data["Residual Exposure (New)"] = residual_exposure
        # Ensure Secondary Risk Owner is included
        insert_data["Secondary Risk Owner"] = data.get("Secondary Risk Owner")


        # Get the actual column names from the database to ensure correct order and inclusion
        cur.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'risk_items' AND table_schema = 'public' ORDER BY ordinal_position;")
        db_column_names = [col[0] for col in cur.fetchall() if col[0].lower() != 'id']

        columns_to_insert = []
        values_to_insert = []
        for col_name in db_column_names:
            columns_to_insert.append(f'"{col_name}"')
            val_to_process = insert_data.get(col_name) # Use .get() to handle missing keys gracefully

            if col_name == "Due Date":
                if pd.notna(val_to_process):
                    try:
                        values_to_insert.append(pd.to_datetime(val_to_process).strftime('%Y-%m-%d'))
                    except ValueError:
                        values_to_insert.append(None)
                elif col_name == "Impact" or col_name == "Likelihood":
                    values_to_insert.append(int(val_to_process) if pd.notna(val_to_process) else None)
                elif col_name == "Inherent Exposure":
                    values_to_insert.append(inherent_exposure)
                elif col_name == "Inherent Rating":
                    values_to_insert.append(inherent_rating)
                elif col_name == "Residual Exposure (New)":
                    values_to_insert.append(residual_exposure)
                elif pd.isna(val_to_process):
                    values_to_insert.append(None)
                else:
                    values_to_insert.append(val_to_process)


        insert_query = f"INSERT INTO risk_items ({', '.join(columns_to_insert)}) VALUES ({', '.join(['%s'] * len(values_to_insert))})"
        cur.execute(insert_query, tuple(values_to_insert))
        
        # Get the ID of the newly inserted risk for audit logging
        cur.execute("SELECT lastval()")
        new_risk_id = cur.fetchone()[0]
        
        conn.commit()
        
        # Log audit trail
        log_audit_trail(
            action='CREATE',
            entity_type='RISK',
            entity_id=new_risk_id,
            entity_identifier=insert_data.get('Risk Number', f'Risk-{new_risk_id}'),
            new_values=insert_data,
            details=f'New risk created: {insert_data.get("Risk Name", "Unknown")}'
        )
        
        if has_request_context():
            flash('Risk added successfully!', 'success')
        return True
    except Exception as e:
        conn.rollback()
        print(f"Error adding risk: {e}")
        if has_request_context():
            flash(f"Error adding risk: {e}", 'danger')
        return False
    finally:
        cur.close()
        conn.close()

def update_risk(data):
    """Updates an existing risk in the risk_items table with enhanced validation."""
    conn = get_db_connection()
    if conn is None: return False
    cur = conn.cursor()
    try:
        # Before updating, perform authorization check
        # Note: get_risk_by_id will flash a message if unauthorized
        existing_risk = get_risk_by_id(data['id'])
        if not existing_risk or not existing_risk.get('can_edit_delete'): # Check explicit edit permission
            flash("You are not authorized to edit this risk.", 'danger')
            return False # Not authorized or risk not found

        # Enhanced validation
        validation_errors = validate_risk_data(data, is_update=True)
        if validation_errors:
            if has_request_context():
                for error in validation_errors:
                    flash(error, 'danger')
            return False

        # Extract validated values
        try:
            impact = int(data.get('Impact')) if data.get('Impact') else None
            likelihood = int(data.get('Likelihood')) if data.get('Likelihood') else None
        except (ValueError, TypeError) as e:
            if has_request_context():
                flash(f"Invalid Impact or Likelihood value: {e}", 'danger')
            return False

        # Calculate Inherent Exposure and Rating
        inherent_exposure = (impact * likelihood) if impact is not None and likelihood is not None else None
        inherent_rating = calculate_inherent_rating(inherent_exposure)

        # Get Control Effectiveness for Residual Exposure calculation
        control_effectiveness = data.get("Control Effectiveness: How effective is the control in addressi") # Updated column name
        # Strip whitespace for robust matching
        if control_effectiveness is not None:
            control_effectiveness = str(control_effectiveness).strip()

        residual_exposure = calculate_residual_exposure(inherent_rating, control_effectiveness)

        print(f"DEBUG (Update): Impact: {impact}, Likelihood: {likelihood}, Inherent Exposure: {inherent_exposure}, Inherent Rating: {inherent_rating}, Control Effectiveness: '{control_effectiveness}', Residual Exposure: '{residual_exposure}'")


        # Prepare data for update, including calculated fields
        update_data = {}
        for col in data.keys():
            if col.lower() != 'id':
                update_data[col] = data[col]

        # Explicitly set calculated fields in update_data
        update_data["Impact"] = impact
        update_data["Likelihood"] = likelihood
        update_data["Inherent Exposure"] = inherent_exposure
        update_data["Inherent Rating"] = inherent_rating
        update_data["Residual Exposure (New)"] = residual_exposure
        # Ensure Secondary Risk Owner is included
        update_data["Secondary Risk Owner"] = data.get("Secondary Risk Owner")


        set_clauses = []
        values = []

        # Get all actual column names from the database to ensure we update all relevant fields
        cur.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'risk_items' AND table_schema = 'public' ORDER BY ordinal_position;")
        all_db_columns = [col[0] for col in cur.fetchall() if col[0].lower() != 'id']

        for col_name in all_db_columns:
            # Only include columns in the SET clause if they are present in update_data
            # This ensures that fields not submitted by the form (e.g., empty textareas)
            # are explicitly set to NULL if their value is empty or None.
            # If a field is not in update_data at all (e.g., if it's a calculated field
            # that wasn't in the original `data` dict from `request.form` but is now
            # explicitly added to `update_data`), it will be included.
            if col_name in update_data: # Only process if the column is in the update_data (from form or calculated)
                set_clauses.append(f'"{col_name}" = %s')
                val_to_process = update_data[col_name]

                if col_name == "Due Date":
                    if pd.notna(val_to_process):
                        try:
                            values.append(pd.to_datetime(val_to_process).strftime('%Y-%m-%d'))
                        except ValueError:
                            values.append(None)
                    else:
                        values.append(None)
                elif col_name in ["Impact", "Likelihood"]:
                    values.append(int(val_to_process) if pd.notna(val_to_process) else None)
                elif pd.isna(val_to_process): # Handle pandas NaT/NaN for general fields
                    values.append(None)
                else:
                    values.append(val_to_process)
            # If a DB column is not in update_data (e.g., if it was not part of the form submission
            # and is not a calculated field), it will be implicitly left unchanged by not including it in the SET clause.


        values.append(data['id']) # Add risk_id for WHERE clause
        update_query = f"UPDATE risk_items SET {', '.join(set_clauses)} WHERE id = %s"
        cur.execute(update_query, tuple(values))
        
        # Log audit trail
        log_audit_trail(
            action='UPDATE',
            entity_type='RISK',
            entity_id=data['id'],
            entity_identifier=existing_risk.get('Risk Number', f'Risk-{data["id"]}'),
            old_values=existing_risk,
            new_values=update_data,
            details=f'Risk updated: {update_data.get("Risk Name", "Unknown")}'
        )
        
        conn.commit()
        if has_request_context():
            flash('Risk updated successfully!', 'success')
        return True
    except Exception as e:
        conn.rollback()
        print(f"Error updating risk: {e}")
        if has_request_context():
            flash(f"Error updating risk: {e}", 'danger')
        return False
    finally:
        cur.close()
        conn.close()

def delete_risk(risk_id):
    """Deletes a risk from the risk_items table."""
    conn = get_db_connection()
    if conn is None: return False
    cur = conn.cursor()
    try:
        # Fetch risk to check authorization before deleting
        risk_to_delete = get_risk_by_id(risk_id) # This call now includes auth check
        if not risk_to_delete or not risk_to_delete.get('can_edit_delete'): # Check explicit delete permission
            flash("You are not authorized to delete this risk.", 'danger')
            return False

        # Log audit trail before deletion
        log_audit_trail(
            action='DELETE',
            entity_type='RISK',
            entity_id=risk_id,
            entity_identifier=risk_to_delete.get('Risk Number', f'Risk-{risk_id}'),
            old_values=risk_to_delete,
            details=f'Risk deleted: {risk_to_delete.get("Risk Name", "Unknown")}'
        )
        
        cur.execute('DELETE FROM risk_items WHERE id = %s;', (risk_id,))
        conn.commit()
        if has_request_context():
            flash('Risk deleted successfully!', 'success')
        return True
    except Exception as e:
        conn.rollback()
        print(f"Error deleting risk: {e}")
        if has_request_context():
            flash(f"Error deleting risk: {e}", 'danger')
        return False
    finally:
        cur.close()
        conn.close()

# --- API Endpoints for Unique Column Values ---
@app.route('/api/unique_values/<column_name>')
@login_required
def get_unique_column_values(column_name):
    conn = get_db_connection()
    if conn is None:
        return jsonify({'error': 'Database connection failed'}), 500
    cur = conn.cursor()
    try:
        # Sanitize column_name to prevent SQL injection (though Flask's routing helps)
        # Ensure the column name is valid and quoted for PostgreSQL
        valid_columns = [
            "ISP Pillar", "Goal", "Risk Category (As per the approved RAT)",
            "Control Effectiveness: How effective is the control in addressi", # Updated column name
            "Type of Control (Preventative/Detective)", "Control Frequency",
            "Action Owner", "Status" # Risk Owner and Secondary Risk Owner are handled separately
        ]
        if column_name not in valid_columns:
            return jsonify({'error': 'Invalid column name'}), 400

        query = f'SELECT DISTINCT "{column_name}" FROM risk_items WHERE "{column_name}" IS NOT NULL ORDER BY "{column_name}";'
        cur.execute(query)
        values = [row[0] for row in cur.fetchall()]
        return jsonify(values)
    except Exception as e:
        print(f"Error fetching unique values for {column_name}: {e}")
        return jsonify({'error': f'Error fetching unique values: {e}'}), 500
    finally:
        cur.close()
        conn.close()

# --- API Endpoints for Chart Data ---
@app.route('/api/chart_data/inherent_residual')
@login_required
def get_inherent_residual_chart_data():
    conn = get_db_connection()
    if conn is None:
        return jsonify({'error': 'Database connection failed'}), 500
    cur = conn.cursor()
    try:
        # Query to get counts for each combination of Inherent Rating and Residual Exposure
        cur.execute("""
            SELECT
                "Inherent Rating",
                "Residual Exposure (New)",
                COUNT(*) as count
            FROM risk_items
            WHERE "Inherent Rating" IS NOT NULL AND "Residual Exposure (New)" IS NOT NULL
            GROUP BY "Inherent Rating", "Residual Exposure (New)"
            ORDER BY "Inherent Rating", "Residual Exposure (New)";
        """)
        data = cur.fetchall()
        # Convert to list of dictionaries for JSON
        chart_data = []
        for row in data:
            chart_data.append({
                "inherent_rating": row[0],
                "residual_exposure": row[1],
                "count": row[2]
            })
        return jsonify(chart_data)
    except Exception as e:
        print(f"Error fetching inherent/residual chart data: {e}")
        return jsonify({'error': f'Error fetching chart data: {e}'}), 500
    finally:
        cur.close()
        conn.close()

@app.route('/api/chart_data/due_date_status')
@login_required
def get_due_date_status_chart_data():
    conn = get_db_connection()
    if conn is None:
        return jsonify({'error': 'Database connection failed'}), 500
    cur = conn.cursor()
    try:
        # Fetch all relevant data to calculate status in Python (more flexible)
        cur.execute('SELECT "Due Date" FROM risk_items WHERE "Due Date" IS NOT NULL;')
        due_dates = cur.fetchall()

        on_target_count = 0
        behind_schedule_count = 0
        current_date = datetime.date.today()

        for date_tuple in due_dates:
            due_date = date_tuple[0]
            if isinstance(due_date, datetime.datetime):
                due_date = due_date.date() # Convert datetime to date for comparison

            if due_date < current_date:
                behind_schedule_count += 1
            else:
                on_target_count += 1

        chart_data = [
            {"status": "Behind Schedule", "count": behind_schedule_count, "color": "red"},
            {"status": "On Target", "count": on_target_count, "color": "green"}
        ]
        return jsonify(chart_data)
    except Exception as e:
        print(f"Error fetching due date status chart data: {e}")
        return jsonify({'error': f'Error fetching chart data: {e}'}), 500
    finally:
        cur.close()
        conn.close()

@app.route('/api/chart_data/impact_likelihood_matrix')
@login_required
def get_impact_likelihood_matrix_data():
    """API endpoint to get Impact vs Likelihood matrix data for professional risk heat map"""
    conn = get_db_connection()
    if conn is None:
        return jsonify({'error': 'Database connection failed'}), 500
    cur = conn.cursor(cursor_factory=psycopg2.extras.DictCursor)
    try:
        # Get all risks with Impact and Likelihood data
        cur.execute("""
            SELECT 
                "Risk Number",
                "Risk Name",
                "Impact",
                "Likelihood",
                "Inherent Exposure",
                "Inherent Rating",
                "Residual Exposure (New)",
                "Risk Owner"
            FROM risk_items 
            WHERE "Impact" IS NOT NULL 
            AND "Likelihood" IS NOT NULL 
            AND "Impact" BETWEEN 1 AND 5 
            AND "Likelihood" BETWEEN 1 AND 5
        """)
        risks = cur.fetchall()
        
        # Convert to list of dictionaries for JSON serialization
        matrix_data = []
        for risk in risks:
            risk_dict = dict(risk)
            # Ensure numeric values are properly converted
            risk_dict['Impact'] = int(risk_dict['Impact']) if risk_dict['Impact'] else 0
            risk_dict['Likelihood'] = int(risk_dict['Likelihood']) if risk_dict['Likelihood'] else 0
            risk_dict['Inherent Exposure'] = int(risk_dict['Inherent Exposure']) if risk_dict['Inherent Exposure'] else 0
            matrix_data.append(risk_dict)
            
        return jsonify(matrix_data)
    except Exception as e:
        print(f"Error fetching impact likelihood matrix data: {e}")
        return jsonify({'error': f'Error fetching matrix data: {e}'}), 500
    finally:
        cur.close()
        conn.close()

@app.route('/api/chart_data/control_effectiveness')
@login_required
def get_control_effectiveness_chart_data():
    """API endpoint to get Control Effectiveness distribution data"""
    conn = get_db_connection()
    if conn is None:
        return jsonify({'error': 'Database connection failed'}), 500
    cur = conn.cursor()
    try:
        cur.execute("""
            SELECT 
                "Control Effectiveness: How effective is the control in addressi" as control_effectiveness,
                COUNT(*) as count
            FROM risk_items 
            WHERE "Control Effectiveness: How effective is the control in addressi" IS NOT NULL
            GROUP BY "Control Effectiveness: How effective is the control in addressi"
            ORDER BY count DESC
        """)
        data = cur.fetchall()
        
        chart_data = []
        colors = {
            'Very Good': '#10B981',      # Green
            'Good': '#34D399',           # Light Green  
            'Satisfactory': '#FCD34D',   # Yellow
            'Weak': '#F59E0B',           # Orange
            'Unsatisfactory': '#EF4444'  # Red
        }
        
        for row in data:
            effectiveness = row[0]
            count = row[1]
            chart_data.append({
                'effectiveness': effectiveness,
                'count': count,
                'color': colors.get(effectiveness, '#6B7280')  # Default gray
            })
            
        return jsonify(chart_data)
    except Exception as e:
        print(f"Error fetching control effectiveness chart data: {e}")
        return jsonify({'error': f'Error fetching chart data: {e}'}), 500
    finally:
        cur.close()
        conn.close()

@app.route('/api/chart_data/risk_trend_analysis')
@login_required
def get_risk_trend_analysis_data():
    """API endpoint to get risk trend analysis over time"""
    conn = get_db_connection()
    if conn is None:
        return jsonify({'error': 'Database connection failed'}), 500
    cur = conn.cursor()
    try:
        # Get risk counts by month for the last 12 months
        cur.execute("""
            SELECT 
                DATE_TRUNC('month', "Due Date") as month,
                "Inherent Rating",
                COUNT(*) as count
            FROM risk_items 
            WHERE "Due Date" IS NOT NULL 
            AND "Due Date" >= CURRENT_DATE - INTERVAL '12 months'
            GROUP BY DATE_TRUNC('month', "Due Date"), "Inherent Rating"
            ORDER BY month DESC, "Inherent Rating"
        """)
        data = cur.fetchall()
        
        chart_data = []
        for row in data:
            month = row[0].strftime('%Y-%m') if row[0] else 'Unknown'
            rating = row[1] or 'Unknown'
            count = row[2]
            
            chart_data.append({
                'month': month,
                'rating': rating,
                'count': count
            })
            
        return jsonify(chart_data)
    except Exception as e:
        print(f"Error fetching risk trend analysis data: {e}")
        return jsonify({'error': f'Error fetching trend data: {e}'}), 500
    finally:
        cur.close()
        conn.close()

@app.route('/api/chart_data/risk_by_category')
@login_required
def get_risk_by_category_data():
    """API endpoint to get risk distribution by category"""
    conn = get_db_connection()
    if conn is None:
        return jsonify({'error': 'Database connection failed'}), 500
    cur = conn.cursor()
    try:
        cur.execute("""
            SELECT 
                "Risk Category (As per the approved RAT)" as category,
                "Inherent Rating",
                COUNT(*) as count
            FROM risk_items 
            WHERE "Risk Category (As per the approved RAT)" IS NOT NULL
            GROUP BY "Risk Category (As per the approved RAT)", "Inherent Rating"
            ORDER BY count DESC
        """)
        data = cur.fetchall()
        
        chart_data = []
        for row in data:
            category = row[0] or 'Unknown'
            rating = row[1] or 'Unknown'
            count = row[2]
            
            chart_data.append({
                'category': category,
                'rating': rating,
                'count': count
            })
            
        return jsonify(chart_data)
    except Exception as e:
        print(f"Error fetching risk by category data: {e}")
        return jsonify({'error': f'Error fetching category data: {e}'}), 500
    finally:
        cur.close()
        conn.close()

@app.route('/api/risks/advanced_search')
@login_required
def advanced_risk_search():
    """Advanced search and filtering for risks with multiple criteria"""
    conn = get_db_connection()
    if conn is None:
        return jsonify({'error': 'Database connection failed'}), 500
    
    cur = conn.cursor(cursor_factory=psycopg2.extras.DictCursor)
    
    try:
        # Get search parameters from query string
        search_text = request.args.get('q', '')
        category = request.args.get('category', '')
        status = request.args.get('status', '')
        inherent_rating = request.args.get('inherent_rating', '')
        residual_priority = request.args.get('residual_priority', '')
        risk_owner = request.args.get('risk_owner', '')
        due_date_from = request.args.get('due_date_from', '')
        due_date_to = request.args.get('due_date_to', '')
        impact_min = request.args.get('impact_min', '')
        impact_max = request.args.get('impact_max', '')
        likelihood_min = request.args.get('likelihood_min', '')
        likelihood_max = request.args.get('likelihood_max', '')
        
        # Build dynamic query based on user permissions and filters
        where_conditions = []
        params = []
        
        # Base authorization filter
        if current_user.role != 'ADMINISTRATOR':
            where_conditions.append('("Risk Owner" = %s OR "Secondary Risk Owner" = %s OR id IN (SELECT risk_id FROM risk_access WHERE user_id = %s))')
            params.extend([current_user.username, current_user.username, current_user.id])
        
        # Text search across multiple fields
        if search_text:
            text_condition = '''(
                "Risk Name" ILIKE %s OR 
                "Risk Description" ILIKE %s OR 
                "Risk Number" ILIKE %s OR
                "Root Cause" ILIKE %s OR
                "Consequences" ILIKE %s
            )'''
            search_pattern = f'%{search_text}%'
            where_conditions.append(text_condition)
            params.extend([search_pattern] * 5)
        
        # Category filter
        if category:
            where_conditions.append('"Risk Category (As per the approved RAT)" = %s')
            params.append(category)
        
        # Status filter
        if status:
            where_conditions.append('"Status" = %s')
            params.append(status)
        
        # Inherent rating filter
        if inherent_rating:
            where_conditions.append('"Inherent Rating" = %s')
            params.append(inherent_rating)
        
        # Residual priority filter
        if residual_priority:
            where_conditions.append('"Residual Exposure (New)" = %s')
            params.append(residual_priority)
        
        # Risk owner filter
        if risk_owner:
            where_conditions.append('("Risk Owner" = %s OR "Secondary Risk Owner" = %s)')
            params.extend([risk_owner, risk_owner])
        
        # Due date range filter
        if due_date_from:
            where_conditions.append('"Due Date" >= %s')
            params.append(due_date_from)
        if due_date_to:
            where_conditions.append('"Due Date" <= %s')
            params.append(due_date_to)
        
        # Impact range filter
        if impact_min:
            where_conditions.append('"Impact" >= %s')
            params.append(int(impact_min))
        if impact_max:
            where_conditions.append('"Impact" <= %s')
            params.append(int(impact_max))
        
        # Likelihood range filter
        if likelihood_min:
            where_conditions.append('"Likelihood" >= %s')
            params.append(int(likelihood_min))
        if likelihood_max:
            where_conditions.append('"Likelihood" <= %s')
            params.append(int(likelihood_max))
        
        # Apply license restrictions
        is_licensed = validate_license()
        limit_clause = "LIMIT 5" if not is_licensed else ""
        
        # Build final query
        base_query = "SELECT * FROM risk_items"
        if where_conditions:
            base_query += " WHERE " + " AND ".join(where_conditions)
        
        base_query += f' ORDER BY "Risk Number" {limit_clause}'
        
        cur.execute(base_query, params)
        risks = cur.fetchall()
        
        # Convert to list of dictionaries
        result = []
        for risk in risks:
            risk_dict = dict(risk)
            # Format dates
            for key, value in risk_dict.items():
                if isinstance(value, (datetime.date, datetime.datetime, pd.Timestamp)) and pd.notna(value):
                    risk_dict[key] = value.strftime('%Y-%m-%d')
            result.append(risk_dict)
        
        return jsonify({
            'risks': result,
            'total_count': len(result),
            'search_criteria': {
                'text': search_text,
                'category': category,
                'status': status,
                'inherent_rating': inherent_rating,
                'residual_priority': residual_priority,
                'risk_owner': risk_owner,
                'due_date_range': f"{due_date_from} to {due_date_to}" if due_date_from or due_date_to else None
            }
        })
        
    except Exception as e:
        print(f"Error in advanced search: {e}")
        return jsonify({'error': f'Search failed: {str(e)}'}), 500
    finally:
        cur.close()
        conn.close()

@app.route('/api/risks/workflow_status/<int:risk_id>', methods=['POST'])
@login_required
def update_workflow_status(risk_id):
    """Update workflow status for a risk"""
    try:
        new_status = request.json.get('status')
        comments = request.json.get('comments', '')
        
        # Validate status
        valid_statuses = ['Open', 'In Progress', 'Under Review', 'Closed', 'On Hold', 'Cancelled']
        if new_status not in valid_statuses:
            return jsonify({'error': 'Invalid status'}), 400
        
        # Check if user has permission to update this risk
        risk = get_risk_by_id(risk_id)
        if not risk or not risk.get('can_edit_delete'):
            return jsonify({'error': 'Unauthorized'}), 403
        
        # Update the risk status
        conn = get_db_connection()
        if conn is None:
            return jsonify({'error': 'Database connection failed'}), 500
        
        cur = conn.cursor()
        cur.execute('UPDATE risk_items SET "Status" = %s WHERE id = %s', (new_status, risk_id))
        
        # Log the workflow change
        log_audit_trail(
            action='WORKFLOW_UPDATE',
            entity_type='RISK',
            entity_id=risk_id,
            entity_identifier=risk.get('Risk Number', f'Risk-{risk_id}'),
            old_values={'Status': risk.get('Status')},
            new_values={'Status': new_status},
            details=f'Status changed to {new_status}. Comments: {comments}'
        )
        
        conn.commit()
        return jsonify({'success': True, 'message': f'Status updated to {new_status}'})
        
    except Exception as e:
        print(f"Error updating workflow status: {e}")
        return jsonify({'error': f'Failed to update status: {str(e)}'}), 500
    finally:
        if 'cur' in locals():
            cur.close()
        if 'conn' in locals():
            conn.close()

@app.route('/api/risks/filter_options')
@login_required
def get_filter_options():
    """Get available filter options for advanced search"""
    conn = get_db_connection()
    if conn is None:
        return jsonify({'error': 'Database connection failed'}), 500
    
    cur = conn.cursor()
    
    try:
        filter_options = {}
        
        # Get unique categories
        cur.execute('SELECT DISTINCT "Risk Category (As per the approved RAT)" FROM risk_items WHERE "Risk Category (As per the approved RAT)" IS NOT NULL ORDER BY "Risk Category (As per the approved RAT)"')
        filter_options['categories'] = [row[0] for row in cur.fetchall()]
        
        # Get unique statuses
        cur.execute('SELECT DISTINCT "Status" FROM risk_items WHERE "Status" IS NOT NULL ORDER BY "Status"')
        filter_options['statuses'] = [row[0] for row in cur.fetchall()]
        
        # Get unique inherent ratings
        cur.execute('SELECT DISTINCT "Inherent Rating" FROM risk_items WHERE "Inherent Rating" IS NOT NULL ORDER BY "Inherent Rating"')
        filter_options['inherent_ratings'] = [row[0] for row in cur.fetchall()]
        
        # Get unique residual priorities
        cur.execute('SELECT DISTINCT "Residual Exposure (New)" FROM risk_items WHERE "Residual Exposure (New)" IS NOT NULL ORDER BY "Residual Exposure (New)"')
        filter_options['residual_priorities'] = [row[0] for row in cur.fetchall()]
        
        # Get unique risk owners
        cur.execute('SELECT DISTINCT "Risk Owner" FROM risk_items WHERE "Risk Owner" IS NOT NULL ORDER BY "Risk Owner"')
        primary_owners = [row[0] for row in cur.fetchall()]
        
        cur.execute('SELECT DISTINCT "Secondary Risk Owner" FROM risk_items WHERE "Secondary Risk Owner" IS NOT NULL ORDER BY "Secondary Risk Owner"')
        secondary_owners = [row[0] for row in cur.fetchall()]
        
        # Combine and deduplicate owners
        all_owners = list(set(primary_owners + secondary_owners))
        all_owners.sort()
        filter_options['risk_owners'] = all_owners
        
        return jsonify(filter_options)
        
    except Exception as e:
        print(f"Error fetching filter options: {e}")
        return jsonify({'error': f'Failed to fetch filter options: {str(e)}'}), 500
    finally:
        cur.close()
        conn.close()


@app.route('/api/dashboard/metrics')
@login_required
def get_dashboard_metrics():
    """Get real-time dashboard metrics data"""
    conn = get_db_connection()
    if conn is None:
        return jsonify({'error': 'Database connection failed'}), 500
    
    cur = conn.cursor()
    
    try:
        # Get total risk count
        cur.execute('SELECT COUNT(*) FROM risk_items')
        total_risks = cur.fetchone()[0]
        
        # Get high priority risks (Inherent Exposure >= 15 or Inherent Rating = 'High')
        cur.execute('''
            SELECT COUNT(*) FROM risk_items 
            WHERE "Inherent Exposure" >= 15 
            OR "Inherent Rating" IN ('High', 'Extreme')
        ''')
        high_priority_risks = cur.fetchone()[0]
        
        # Calculate risk coverage (percentage of risks with controls)
        cur.execute('''
            SELECT 
                COUNT(*) as total,
                COUNT(CASE WHEN "Current Controls (What mechanism do we have in place to ensure the achievement of objectives?)" IS NOT NULL 
                           AND "Current Controls (What mechanism do we have in place to ensure the achievement of objectives?)" != '' 
                           THEN 1 END) as with_controls
            FROM risk_items
        ''')
        coverage_data = cur.fetchone()
        total_for_coverage = coverage_data[0]
        with_controls = coverage_data[1]
        risk_coverage = round((with_controls / total_for_coverage * 100) if total_for_coverage > 0 else 0)
        
        # Get overdue risks (Due Date < current date and Status not in completed states)
        cur.execute('''
            SELECT COUNT(*) FROM risk_items 
            WHERE "Due Date" < CURRENT_DATE 
            AND "Status" NOT IN ('Resolved', 'Closed', 'Completed')
            AND "Due Date" IS NOT NULL
        ''')
        overdue_risks = cur.fetchone()[0]
        
        # Calculate trends (simplified - comparing to half of total for demo)
        total_last_period = max(1, total_risks - 2)  # Simulate previous period
        risk_trend = round(((total_risks - total_last_period) / total_last_period * 100))
        
        high_last_period = max(1, high_priority_risks - 1)
        high_trend = round(((high_priority_risks - high_last_period) / high_last_period * 100))
        
        coverage_last_period = max(50, risk_coverage - 5)
        coverage_trend = round(risk_coverage - coverage_last_period)
        
        metrics = {
            'total_risks': {
                'count': total_risks,
                'trend': f"{'+' if risk_trend >= 0 else ''}{risk_trend}% from last period"
            },
            'high_priority': {
                'count': high_priority_risks,
                'trend': f"{'+' if high_trend >= 0 else ''}{high_trend}% from last period" if high_priority_risks > 0 else "No high priority risks"
            },
            'risk_coverage': {
                'percentage': risk_coverage,
                'trend': f"{'+' if coverage_trend >= 0 else ''}{coverage_trend}% from last period"
            },
            'overdue_items': {
                'count': overdue_risks,
                'trend': "Requires attention" if overdue_risks > 0 else "All items on track"
            }
        }
        
        return jsonify(metrics)
        
    except Exception as e:
        print(f"Error fetching dashboard metrics: {e}")
        return jsonify({'error': f'Failed to fetch dashboard metrics: {str(e)}'}), 500
    finally:
        cur.close()
        conn.close()

# --- Export Routes ---
@app.route('/api/export/excel')
@login_required
def export_excel():
    """Export risk data to Excel format"""
    try:
        # Get all risk data
        conn = get_db_connection()
        if conn is None:
            return jsonify({'error': 'Database connection failed'}), 500
        
        cur = conn.cursor(cursor_factory=psycopg2.extras.DictCursor)
        
        # Apply license restrictions
        is_licensed = validate_license()
        limit_clause = "LIMIT 5" if not is_licensed else ""
        
        # Get filtered data based on user permissions
        if current_user.role == 'ADMINISTRATOR':
            query = f'SELECT * FROM risk_items ORDER BY "Risk Number" {limit_clause}'
        else:
            query = f'''SELECT * FROM risk_items 
                       WHERE "Risk Owner" = %s 
                       OR "Secondary Risk Owner" = %s 
                       OR id IN (SELECT risk_id FROM risk_access WHERE user_id = %s) 
                       ORDER BY "Risk Number" {limit_clause}'''
        
        if current_user.role == 'ADMINISTRATOR':
            cur.execute(query)
        else:
            cur.execute(query, (current_user.username, current_user.username, current_user.id))
        
        risks = cur.fetchall()
        
        if not risks:
            return jsonify({'error': 'No risk data available for export'}), 404
        
        # Convert to pandas DataFrame
        df = pd.DataFrame([dict(risk) for risk in risks])
        
        # Create Excel file in memory
        output = BytesIO()
        
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            # Main risk data sheet
            df.to_excel(writer, sheet_name='Risk Register', index=False)
            
            # Get workbook and worksheet objects
            workbook = writer.book
            worksheet = writer.sheets['Risk Register']
            
            # Add formatting
            header_format = workbook.add_format({
                'bold': True,
                'text_wrap': True,
                'valign': 'top',
                'fg_color': '#D7E4BC',
                'border': 1
            })
            
            # Format headers
            for col_num, value in enumerate(df.columns.values):
                worksheet.write(0, col_num, value, header_format)
                worksheet.set_column(col_num, col_num, 15)  # Set column width
            
            # Create summary sheet
            if len(risks) > 0:
                # Summary statistics
                summary_data = {
                    'Metric': ['Total Risks', 'High Priority (1-2)', 'Medium Priority (3)', 'Low Priority (4-5)', 
                              'Extreme Risk', 'High Risk', 'Medium Risk', 'Low Risk'],
                    'Count': [0, 0, 0, 0, 0, 0, 0, 0]
                }
                
                # Calculate metrics
                total_risks = len(risks)
                summary_data['Count'][0] = total_risks
                
                for risk in risks:
                    # Priority analysis
                    residual = risk.get('Residual Exposure (New)', '')
                    if 'Priority 1' in residual or 'Priority 2' in residual:
                        summary_data['Count'][1] += 1
                    elif 'Priority 3' in residual:
                        summary_data['Count'][2] += 1
                    elif 'Priority 4' in residual or 'Priority 5' in residual:
                        summary_data['Count'][3] += 1
                    
                    # Inherent rating analysis
                    inherent = risk.get('Inherent Rating', '')
                    if inherent == 'Extreme':
                        summary_data['Count'][4] += 1
                    elif inherent == 'High':
                        summary_data['Count'][5] += 1
                    elif inherent == 'Medium':
                        summary_data['Count'][6] += 1
                    elif inherent == 'Low':
                        summary_data['Count'][7] += 1
                
                summary_df = pd.DataFrame(summary_data)
                summary_df.to_excel(writer, sheet_name='Summary', index=False)
                
                # Format summary sheet
                summary_worksheet = writer.sheets['Summary']
                summary_worksheet.write(0, 0, 'Metric', header_format)
                summary_worksheet.write(0, 1, 'Count', header_format)
                summary_worksheet.set_column(0, 0, 20)
                summary_worksheet.set_column(1, 1, 10)
        
        output.seek(0)
        
        # Create response
        response = make_response(output.getvalue())
        response.headers['Content-Disposition'] = f'attachment; filename=Risk_Register_{datetime.datetime.now().strftime("%Y%m%d_%H%M%S")}.xlsx'
        response.headers['Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        
        return response
        
    except Exception as e:
        print(f"Error exporting to Excel: {e}")
        return jsonify({'error': f'Export failed: {str(e)}'}), 500
    finally:
        if 'cur' in locals():
            cur.close()
        if 'conn' in locals():
            conn.close()

# --- Routes ---

@app.route('/')
@login_required
def index():
    """Redirects to the dashboard if logged in."""
    return redirect(url_for('dashboard'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    """Handles user login."""
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))

    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        user = User.find_by_username(username)

        if user and check_password_hash(user.password_hash, password):
            login_user(user)
            flash('Logged in successfully!', 'success')
            next_page = request.args.get('next')
            return redirect(next_page or url_for('dashboard'))
        else:
            flash('Invalid username or password.', 'danger')
    return render_template('login.html', title='Login')

@app.route('/logout')
@login_required
def logout():
    """Handles user logout."""
    logout_user()
    flash('You have been logged out.', 'info')
    return redirect(url_for('login'))

@app.route('/dashboard')
@login_required
def dashboard():
    """Displays the main dashboard."""
    # Determine if the license is valid to pass to the template for display purposes
    is_licensed = validate_license()
    license_message = ""
    if not is_licensed:
        license_message = "Your license is invalid or expired. Only 5 risk items will be displayed."

    # Pass current_user.username and current_user.role to the template for JS access control
    return render_template('dashboard.html', title='Risk Dashboard', current_user=current_user,
                           is_licensed=is_licensed, license_message=license_message,
                           current_user_username=current_user.username,
                           current_user_role=current_user.role)

@app.route('/admin')
@login_required
@role_required('ADMINISTRATOR')
def admin_panel():
    """Displays the administrator panel."""
    # Fetch current license status and details for display
    conn = get_db_connection()
    license_status_msg = "License Not Configured"
    license_expiry_date = ""
    license_transaction_limit = ""
    # The stored hash itself is not displayed for security reasons, only its validity.

    if conn:
        cur = conn.cursor(cursor_factory=psycopg2.extras.DictCursor)
        try:
            cur.execute("SELECT password_hash, expiry_date, transaction_limit FROM users WHERE username = 'License';")
            license_data = cur.fetchone()

            if license_data:
                stored_hash = license_data['password_hash']
                expiry_date = license_data['expiry_date']
                transaction_limit = license_data['transaction_limit']

                if not stored_hash or not expiry_date or transaction_limit is None:
                    license_status_msg = "License Incomplete"
                elif expiry_date < datetime.date.today():
                    license_status_msg = f"License Expired on {expiry_date.strftime('%Y-%m-%d')}"
                else:
                    # Attempt to validate to confirm hash
                    if validate_license(): # This call checks the hash internally
                        license_status_msg = f"License Active until {expiry_date.strftime('%Y-%m-%d')}"
                    else:
                        license_status_msg = "License Invalid (Hash Mismatch)"

                if expiry_date:
                    license_expiry_date = expiry_date.strftime('%Y-%m-%d')
                if transaction_limit is not None:
                    license_transaction_limit = str(transaction_limit)

            else:
                license_status_msg = "License User Not Found"
        except Exception as e:
            print(f"Error fetching license details for admin panel: {e}")
            license_status_msg = f"Error: {e}"
        finally:
            cur.close()
            conn.close()

    return render_template('admin.html', title='Admin Panel', current_user=current_user,
                           license_status=license_status_msg,
                           license_expiry_date=license_expiry_date,
                           license_transaction_limit=license_transaction_limit)

@app.route('/admin/set_license', methods=['POST'])
@login_required
@role_required('ADMINISTRATOR')
def set_license():
    """
    Handles setting or updating the application license.
    Validates the provided license_key against the provided expiry_date and transaction_limit.
    """
    expiry_date_str = request.form.get('expiry_date')
    transaction_limit_str = request.form.get('transaction_limit')
    provided_license_key = request.form.get('license_key') # New: Get the hash from the form

    if not expiry_date_str or not transaction_limit_str or not provided_license_key:
        flash("Expiry date, transaction limit, and license key are all required.", 'danger')
        return redirect(url_for('admin_panel'))

    try:
        expiry_date = datetime.datetime.strptime(expiry_date_str, '%Y-%m-%d').date()
        transaction_limit = int(transaction_limit_str)
        if transaction_limit < 0:
            raise ValueError("Transaction limit cannot be negative.")
    except (ValueError, TypeError) as e:
        flash(f"Invalid input for license: {e}", 'danger')
        return redirect(url_for('admin_panel'))

    # Generate the expected hash based on the provided date and limit
    expected_hash = generate_license_hash(expiry_date_str, transaction_limit, LICENSE_SECRET_KEY)

    # Compare the provided license key with the expected hash
    if provided_license_key != expected_hash:
        flash("Invalid License Key: The provided key does not match the expiry date and transaction limit.", 'danger')
        return redirect(url_for('admin_panel'))

    conn = get_db_connection()
    if conn is None:
        flash("Database connection failed for license update.", 'danger')
        return redirect(url_for('admin_panel'))
    cur = conn.cursor()
    try:
        # If we reach here, the provided_license_key is valid for the given date and limit
        cur.execute(
            "UPDATE users SET password_hash = %s, expiry_date = %s, transaction_limit = %s WHERE username = 'License';",
            (provided_license_key, expiry_date, transaction_limit) # Store the provided_license_key
        )
        conn.commit()
        flash("License updated successfully!", 'success')
    except Exception as e:
        conn.rollback()
        print(f"Error updating license: {e}")
        flash(f"Error updating license: {e}", 'danger')
    finally:
        cur.close()
        conn.close()
    return redirect(url_for('admin_panel'))


@app.route('/api/upload_risks', methods=['POST'])
@login_required
@role_required('ADMINISTRATOR')
def upload_risks():
    """API endpoint to clear and upload new risk data."""
    if 'file' not in request.files:
        flash('No file part', 'danger')
        return redirect(request.url)

    file = request.files['file']
    if file.filename == '':
        flash('No selected file', 'danger')
        return redirect(request.url)

    # Allowed extensions for import
    allowed_extensions = {'csv', 'xlsx'}
    file_extension = file.filename.rsplit('.', 1)[1].lower() # Define file_extension here

    if file and file_extension in allowed_extensions:
        filename = f'uploaded_risks.{file_extension}' # Standardize filename with correct extension
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(filepath)

        # Call clear_and_import_risks without suppressing flash messages (as it's in a request context)
        if clear_and_import_risks(filepath, is_initial_import=False):
            flash(f'Risk data successfully cleared and imported from {file_extension.upper()} file!', 'success')
            return redirect(url_for('admin_panel'))
        else:
            # clear_and_import_risks now handles its own flash message on failure
            return redirect(request.url)
    else:
        flash('Invalid file type. Please upload a CSV or XLSX file.', 'danger')
        return redirect(request.url)

@app.route('/api/append_risks', methods=['POST'])
@login_required
@role_required('ADMINISTRATOR')
def append_risks_route():
    """API endpoint to append new risk data to existing."""
    if 'file' not in request.files:
        flash('No file part', 'danger')
        return redirect(request.url)

    file = request.files['file']
    if file.filename == '':
        flash('No selected file', 'danger')
        return redirect(request.url)

    allowed_extensions = {'csv', 'xlsx'}
    file_extension = file.filename.rsplit('.', 1)[1].lower() # Define file_extension here

    if file and file_extension in allowed_extensions:
        filename = f'appended_risks.{file_extension}'
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(filepath)

        if append_import_risks(filepath):
            flash(f'Risk data successfully appended from {file_extension.upper()} file!', 'success')
            return redirect(url_for('admin_panel'))
        else:
            # append_import_risks now handles its own flash message on failure
            return redirect(request.url)
    else:
        flash('Invalid file type. Please upload a CSV or XLSX file.', 'danger')
        return redirect(request.url)


@app.route('/api/risks/bulk_update_owner', methods=['POST'])
@login_required
@role_required(['ADMINISTRATOR', 'EDITOR']) # Only admin/editor can bulk update
def api_bulk_update_risk_owner():
    """API endpoint to bulk update the Risk Owner for selected risks."""
    risk_ids = request.json.get('risk_ids')
    new_owner = request.json.get('new_owner')
    update_type = request.json.get('update_type', 'primary') # 'primary' or 'secondary'

    if not risk_ids or not new_owner:
        return jsonify({'success': False, 'message': 'Missing risk IDs or new owner.'}), 400

    conn = get_db_connection()
    if conn is None:
        return jsonify({'success': False, 'message': 'Database connection failed.'}), 500
    cur = conn.cursor()
    try:
        updated_count = 0
        for risk_id in risk_ids:
            # Fetch the risk to perform authorization check
            # Note: get_risk_by_id checks current_user's ownership/admin status
            risk_to_update = get_risk_by_id(risk_id)
            if not risk_to_update or not risk_to_update.get('can_edit_delete'): # Ensure user has edit permission
                # Skip if not authorized or risk not found (message already flashed by get_risk_by_id)
                print(f"Skipping risk {risk_id}: Not authorized or not found for bulk update.")
                continue

            if update_type == 'primary':
                cur.execute(
                    'UPDATE risk_items SET "Risk Owner" = %s WHERE id = %s;',
                    (new_owner, risk_id)
                )
            elif update_type == 'secondary':
                cur.execute(
                    'UPDATE risk_items SET "Secondary Risk Owner" = %s WHERE id = %s;',
                    (new_owner, risk_id)
                )
            else:
                return jsonify({'success': False, 'message': 'Invalid update type.'}), 400

            if cur.rowcount > 0:
                updated_count += 1
        conn.commit()
        return jsonify({'success': True, 'message': f'Successfully updated {updated_count} risks.'})
    except Exception as e:
        conn.rollback()
        print(f"Error bulk updating risks: {e}")
        return jsonify({'success': False, 'message': f'Error bulk updating risks: {e}'}), 500
    finally:
        cur.close()
        conn.close()


@app.route('/api/risk_owners')
@login_required
def get_risk_owners():
    """
    API endpoint to get unique risk owners from the risk_items table.
    Combines primary and secondary owners for the dashboard main dropdown.
    """
    conn = get_db_connection()
    if conn is None:
        return jsonify({'error': 'Database connection failed'}), 500
    cur = conn.cursor()
    try:
        # Fetch unique primary risk owners from risk_items
        cur.execute('SELECT DISTINCT "Risk Owner" FROM risk_items WHERE "Risk Owner" IS NOT NULL;')
        primary_owners = [row[0] for row in cur.fetchall()]

        # Fetch unique secondary risk owners from risk_items
        cur.execute('SELECT DISTINCT "Secondary Risk Owner" FROM risk_items WHERE "Secondary Risk Owner" IS NOT NULL;')
        secondary_owners = [row[0] for row in cur.fetchall()]

        # Combine and get unique list, then sort
        all_owners = sorted(list(set(primary_owners + secondary_owners)))
        return jsonify(all_owners)
    except Exception as e:
        print(f"Error fetching risk owners for dashboard dropdown: {e}")
        return jsonify({'error': f'Error fetching risk owners: {e}'}), 500
    finally:
        cur.close()
        conn.close()

@app.route('/api/primary_risk_owners')
@login_required
def get_primary_risk_owners():
    """API endpoint to get unique primary risk owners from the risk_items table."""
    conn = get_db_connection()
    if conn is None:
        return jsonify({'error': 'Database connection failed'}), 500
    cur = conn.cursor()
    try:
        cur.execute('SELECT DISTINCT "Risk Owner" FROM risk_items WHERE "Risk Owner" IS NOT NULL ORDER BY "Risk Owner";')
        owners = [row[0] for row in cur.fetchall()]
        return jsonify(owners)
    except Exception as e:
        print(f"Error fetching primary risk owners: {e}")
        return jsonify({'error': f'Error fetching primary risk owners: {e}'}), 500
    finally:
        cur.close()
        conn.close()

@app.route('/api/secondary_risk_owners')
@login_required
def get_secondary_risk_owners():
    """API endpoint to get unique secondary risk owners from the risk_items table."""
    conn = get_db_connection()
    if conn is None:
        return jsonify({'error': 'Database connection failed'}), 500
    cur = conn.cursor()
    try:
        cur.execute('SELECT DISTINCT "Secondary Risk Owner" FROM risk_items WHERE "Secondary Risk Owner" IS NOT NULL ORDER BY "Secondary Risk Owner";')
        owners = [row[0] for row in cur.fetchall()]
        return jsonify(owners)
    except Exception as e:
        print(f"Error fetching secondary risk owners: {e}")
        return jsonify({'error': f'Error fetching secondary risk owners: {e}'}), 500
    finally:
        cur.close()
        conn.close()


@app.route('/api/all_risks_for_dashboard')
@login_required
def get_all_risks_for_dashboard():
    """
    API endpoint to get all risk items for the dashboard,
    filtered by primary and/or secondary owner, and applying license limit.
    """
    conn = get_db_connection()
    if conn is None:
        return jsonify({'error': 'Database connection failed'}), 500
    cur = conn.cursor(cursor_factory=psycopg2.extras.DictCursor)
    try:
        is_licensed = validate_license()
        limit_clause = "LIMIT 5" if not is_licensed else "" # Apply limit if license is not valid

        primary_owner_filter = request.args.get('primary_owner')
        secondary_owner_filter = request.args.get('secondary_owner')

        where_clauses = []
        query_params = []

        # Base authorization filter for non-admins
        if current_user.role != 'ADMINISTRATOR':
            # User must be either primary or secondary owner OR have explicit access
            where_clauses.append('("Risk Owner" = %s OR "Secondary Risk Owner" = %s OR id IN (SELECT risk_id FROM risk_access WHERE user_id = %s))')
            query_params.extend([current_user.username, current_user.username, current_user.id])
        
        # Add primary owner filter if specified and not 'all_risks'
        if primary_owner_filter and primary_owner_filter != 'all_risks':
            where_clauses.append('"Risk Owner" = %s')
            query_params.append(primary_owner_filter)
        
        # Add secondary owner filter if specified and not 'all_risks'
        if secondary_owner_filter and secondary_owner_filter != 'all_risks':
            where_clauses.append('"Secondary Risk Owner" = %s')
            query_params.append(secondary_owner_filter)

        # Construct the full WHERE clause
        full_where_clause = ""
        if where_clauses:
            full_where_clause = " WHERE " + " AND ".join(where_clauses)
        
        # Construct the final query
        query = f'SELECT * FROM risk_items {full_where_clause} {limit_clause};'
        
        cur.execute(query, tuple(query_params))
        
        risks_data = cur.fetchall()

        risks = []
        for row in risks_data:
            risk_dict = dict(row)
            for key, value in risk_dict.items():
                if isinstance(value, (datetime.date, datetime.datetime, pd.Timestamp)) and pd.notna(value):
                    risk_dict[key] = value.strftime('%Y-%m-%d')
            risks.append(risk_dict)

        return jsonify(risks)
    except Exception as e:
        print(f"Error fetching all risks for dashboard: {e}")
        return jsonify({'error': f'Error fetching all risks for dashboard: {e}'}), 500
    finally:
        cur.close()
        conn.close()


@app.route('/api/all_risks')
@login_required
def get_all_risks():
    """
    API endpoint to get all risk items (primarily for column names).
    This endpoint is NOT limited by license, as it's used to determine table structure.
    """
    conn = get_db_connection()
    if conn is None:
        return jsonify({'error': 'Database connection failed'}), 500
    cur = conn.cursor(cursor_factory=psycopg2.extras.DictCursor) # Use DictCursor
    try:
        # Fetch only one row to get column names reliably
        cur.execute('SELECT * FROM risk_items LIMIT 1;')
        sample_risk = cur.fetchone()

        if sample_risk:
            # Convert DictRow to a regular dictionary
            risk_dict = dict(sample_risk)
            # Return a list containing this single dictionary
            return jsonify([risk_dict])
        else:
            # If table is empty, return an an empty list or a placeholder with expected columns
            # To get column names even if table is empty, we can query information_schema
            cur.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'risk_items' AND table_schema = 'public' ORDER BY ordinal_position;")
            column_names = [col[0] for col in cur.fetchall()]
            # Create a dummy dictionary with None values for all columns
            empty_risk_dict = {col: None for col in column_names}
            return jsonify([empty_risk_dict]) # Return a structure with column names

    except Exception as e:
        print(f"Error fetching all risks (for columns): {e}")
        return jsonify({'error': f'Error fetching all risks (for columns): {e}'}), 500
    finally:
        cur.close()
        conn.close()

# --- Audit Trail API Routes ---
@app.route('/api/audit/trail')
@login_required
@role_required('ADMINISTRATOR')  # Only administrators can view audit trail
def get_audit_trail():
    """Get audit trail entries for compliance reporting"""
    try:
        conn = get_db_connection()
        if conn is None:
            return jsonify({'error': 'Database connection failed'}), 500
        
        cur = conn.cursor(cursor_factory=psycopg2.extras.DictCursor)
        
        # Get query parameters for filtering
        page = int(request.args.get('page', 1))
        per_page = int(request.args.get('per_page', 50))
        action_filter = request.args.get('action', '')
        entity_type_filter = request.args.get('entity_type', '')
        user_filter = request.args.get('user', '')
        date_from = request.args.get('date_from', '')
        date_to = request.args.get('date_to', '')
        
        # Build query conditions
        where_conditions = []
        params = []
        
        if action_filter:
            where_conditions.append('action = %s')
            params.append(action_filter)
        
        if entity_type_filter:
            where_conditions.append('entity_type = %s')
            params.append(entity_type_filter)
        
        if user_filter:
            where_conditions.append('username ILIKE %s')
            params.append(f'%{user_filter}%')
        
        if date_from:
            where_conditions.append('timestamp >= %s')
            params.append(date_from)
        
        if date_to:
            where_conditions.append('timestamp <= %s')
            params.append(date_to)
        
        # Build query
        base_query = "SELECT * FROM audit_trail"
        count_query = "SELECT COUNT(*) FROM audit_trail"
        
        if where_conditions:
            where_clause = " WHERE " + " AND ".join(where_conditions)
            base_query += where_clause
            count_query += where_clause
        
        # Get total count
        cur.execute(count_query, params)
        total_count = cur.fetchone()[0]
        
        # Get paginated results
        offset = (page - 1) * per_page
        base_query += " ORDER BY timestamp DESC LIMIT %s OFFSET %s"
        params.extend([per_page, offset])
        
        cur.execute(base_query, params)
        audit_entries = cur.fetchall()
        
        # Convert to list of dictionaries
        result = []
        for entry in audit_entries:
            entry_dict = dict(entry)
            # Format timestamp
            if entry_dict['timestamp']:
                entry_dict['timestamp'] = entry_dict['timestamp'].isoformat()
            result.append(entry_dict)
        
        return jsonify({
            'audit_entries': result,
            'total_count': total_count,
            'page': page,
            'per_page': per_page,
            'total_pages': (total_count + per_page - 1) // per_page
        })
        
    except Exception as e:
        print(f"Error fetching audit trail: {e}")
        return jsonify({'error': f'Failed to fetch audit trail: {str(e)}'}), 500
    finally:
        if 'cur' in locals():
            cur.close()
        if 'conn' in locals():
            conn.close()

@app.route('/api/audit/summary')
@login_required
@role_required('ADMINISTRATOR')
def get_audit_summary():
    """Get audit trail summary statistics"""
    try:
        conn = get_db_connection()
        if conn is None:
            return jsonify({'error': 'Database connection failed'}), 500
        
        cur = conn.cursor()
        
        # Get action counts
        cur.execute("""
            SELECT action, COUNT(*) as count
            FROM audit_trail
            WHERE timestamp >= NOW() - INTERVAL '30 days'
            GROUP BY action
            ORDER BY count DESC
        """)
        action_counts = [{'action': row[0], 'count': row[1]} for row in cur.fetchall()]
        
        # Get user activity
        cur.execute("""
            SELECT username, COUNT(*) as count
            FROM audit_trail
            WHERE timestamp >= NOW() - INTERVAL '30 days'
            GROUP BY username
            ORDER BY count DESC
            LIMIT 10
        """)
        user_activity = [{'username': row[0], 'count': row[1]} for row in cur.fetchall()]
        
        # Get recent activity
        cur.execute("""
            SELECT timestamp, username, action, entity_type, entity_identifier, details
            FROM audit_trail
            ORDER BY timestamp DESC
            LIMIT 20
        """)
        recent_activity = []
        for row in cur.fetchall():
            recent_activity.append({
                'timestamp': row[0].isoformat(),
                'username': row[1],
                'action': row[2],
                'entity_type': row[3],
                'entity_identifier': row[4],
                'details': row[5]
            })
        
        return jsonify({
            'action_counts': action_counts,
            'user_activity': user_activity,
            'recent_activity': recent_activity
        })
        
    except Exception as e:
        print(f"Error fetching audit summary: {e}")
        return jsonify({'error': f'Failed to fetch audit summary: {str(e)}'}), 500
    finally:
        if 'cur' in locals():
            cur.close()
        if 'conn' in locals():
            conn.close()

# --- Export Routes ---

@app.route('/risk/add', methods=['GET', 'POST'])
@login_required
@role_required(['ADMINISTRATOR', 'EDITOR'])
def add_risk_route():
    """Handles adding a new risk."""
    if request.method == 'POST':
        risk_data = {key: request.form[key] for key in request.form.keys()}
        if add_risk(risk_data):
            # Flash message handled inside add_risk now
            return redirect(url_for('dashboard'))
        else:
            # If add_risk fails, the flash message is already set by add_risk
            # Re-render the form with the data that was submitted and dropdowns
            dropdown_data = fetch_all_dropdown_data()
            # Fetch all usernames for Risk Owner and Secondary Risk Owner dropdowns
            risk_owners_list = get_all_active_usernames() # This fetches from users table for form
            return render_template('risk_form.html', title='Add New Risk', risk=risk_data, current_user=current_user, form_action=url_for('add_risk_route'), dropdown_data=dropdown_data, risk_owners_list=risk_owners_list)
    else:
        # Get all column names to populate empty form for new risk
        conn = get_db_connection()
        if conn is None:
            if has_request_context():
                flash('Database connection error.', 'danger')
            return redirect(url_for('dashboard'))
        cur = conn.cursor()
        try:
            cur.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'risk_items' AND table_schema = 'public' ORDER BY ordinal_position;")
            column_names = [col[0] for col in cur.fetchall() if col[0].lower() != 'id']
            empty_risk = {col: '' for col in column_names} # Create an empty dict for the form
        except Exception as e:
            print(f"Error fetching column names for add form: {e}")
            if has_request_context():
                flash('Error preparing add risk form.', 'danger')
            empty_risk = {}
        finally:
            cur.close()
            conn.close()

        # Get the next available risk number
        next_risk_num = get_next_risk_number()
        empty_risk["Risk Number"] = next_risk_num

        # Fetch unique values for dropdowns
        dropdown_data = fetch_all_dropdown_data()
        # Fetch all usernames for Risk Owner and Secondary Risk Owner dropdowns
        risk_owners_list = get_all_active_usernames() # This fetches from users table for form
        return render_template('risk_form.html', title='Add New Risk', risk=empty_risk, current_user=current_user, form_action=url_for('add_risk_route'), dropdown_data=dropdown_data, risk_owners_list=risk_owners_list)

@app.route('/risk/edit/<int:risk_id>', methods=['GET', 'POST'])
@login_required
@role_required(['ADMINISTRATOR', 'EDITOR', 'VIEWER']) # VIEWER can access if they are owner
def edit_risk_route(risk_id):
    """Handles editing an existing risk."""
    risk = get_risk_by_id(risk_id) # This function now handles authorization
    if not risk:
        # get_risk_by_id will have flashed a message if unauthorized
        return redirect(url_for('dashboard'))

    if request.method == 'POST':
        # Re-check authorization for POST request as well
        # This prevents a user from getting the form, then someone else changing owner, then they submit
        if current_user.role != 'ADMINISTRATOR':
            original_risk = get_risk_by_id(risk_id) # Fetch original to check ownership
            if not original_risk or not original_risk.get('can_edit_delete'): # Check effective permission
                flash("You are not authorized to edit this risk.", 'danger')
                return redirect(url_for('dashboard'))

        risk_data = {key: request.form[key] for key in request.form.keys()}
        # Pass risk_id to update_risk
        risk_data['id'] = risk_id
        if update_risk(risk_data):
            # Flash message handled inside update_risk now
            return redirect(url_for('dashboard'))
        else:
            # If update_risk fails, the flash message is already set by update_risk
            # Re-render form with current data and errors and dropdowns
            dropdown_data = fetch_all_dropdown_data()
            # Fetch all usernames for Risk Owner and Secondary Risk Owner dropdowns
            risk_owners_list = get_all_active_usernames() # This fetches from users table for form
            return render_template('risk_form.html', title='Edit Risk', risk=risk_data, current_user=current_user, form_action=url_for('edit_risk_route', risk_id=risk_id), dropdown_data=dropdown_data, risk_owners_list=risk_owners_list)
    else:
        # Fetch unique values for dropdowns
        dropdown_data = fetch_all_dropdown_data()
        # Fetch all usernames for Risk Owner and Secondary Risk Owner dropdowns
        risk_owners_list = get_all_active_usernames() # This fetches from users table for form
        # Also fetch explicit access users for the form
        explicit_access_users = get_risk_explicit_access(risk_id)

        return render_template('risk_form.html', title='Edit Risk', risk=risk, current_user=current_user, form_action=url_for('edit_risk_route', risk_id=risk_id), dropdown_data=dropdown_data, risk_owners_list=risk_owners_list, explicit_access_users=explicit_access_users)

@app.route('/risk/delete/<int:risk_id>', methods=['POST'])
@login_required
@role_required(['ADMINISTRATOR', 'EDITOR', 'VIEWER']) # VIEWER can access if they are owner
def delete_risk_route(risk_id):
    """Handles deleting a risk."""
    # Authorization check is now handled within delete_risk function itself via get_risk_by_id
    if delete_risk(risk_id):
        pass # Flash message handled inside delete_risk now
    else:
        pass # Flash message handled inside delete_risk now
    return redirect(url_for('dashboard'))

def fetch_all_dropdown_data():
    """Helper function to fetch all unique values for dropdowns."""
    dropdown_data = {}
    dropdown_columns = [
        "ISP Pillar", "Goal", "Risk Category (As per the approved RAT)",
        "Control Effectiveness: How effective is the control in addressi", # Updated column name
        "Type of Control (Preventative/Detective)", "Control Frequency",
        "Action Owner", "Status" # Risk Owner and Secondary Risk Owner are handled separately
    ]
    for col in dropdown_columns:
        # Call get_unique_column_values directly, which handles its own DB connection
        # and returns a Flask Response object. We need to extract the JSON data.
        response = get_unique_column_values(col)
        if response.status_code == 200:
            dropdown_data[col] = response.json
        else:
            dropdown_data[col] = [] # Fallback to empty list on error
    return dropdown_data

def get_all_active_usernames():
    """Fetches all usernames from the 'users' table (excluding 'License') for use in dropdowns."""
    conn = get_db_connection()
    if conn is None: return []
    cur = conn.cursor()
    try:
        cur.execute("SELECT username FROM users WHERE username != 'License' ORDER BY username;")
        usernames = [row[0] for row in cur.fetchall()]
        return usernames
    except Exception as e:
        print(f"Error fetching all active usernames: {e}")
        return []
    finally:
        cur.close()
        conn.close()

# --- Risk Access Management Functions (New) ---
def get_risk_explicit_access(risk_id):
    """Fetches users with explicit access to a specific risk."""
    conn = get_db_connection()
    if conn is None: return []
    cur = conn.cursor(cursor_factory=psycopg2.extras.DictCursor)
    try:
        cur.execute("""
            SELECT u.id as user_id, u.username, ra.permission_level
            FROM risk_access ra
            JOIN users u ON ra.user_id = u.id
            WHERE ra.risk_id = %s ORDER BY u.username;
        """, (risk_id,))
        access_users = [dict(row) for row in cur.fetchall()]
        return access_users
    except Exception as e:
        print(f"Error fetching explicit access for risk {risk_id}: {e}")
        return []
    finally:
        cur.close()
        conn.close()

def add_explicit_risk_access(risk_id, username, permission_level):
    """Adds explicit access for a user to a risk."""
    conn = get_db_connection()
    if conn is None: return False
    cur = conn.cursor()
    try:
        cur.execute("SELECT id FROM users WHERE username = %s;", (username,))
        user_data = cur.fetchone()
        if not user_data:
            if has_request_context():
                flash(f"User '{username}' not found.", 'danger')
            return False
        user_id = user_data[0]

        # Prevent adding access for 'admin' or 'License' (they have implicit access/special role)
        if username == 'admin' or username == 'License':
            if has_request_context():
                flash(f"Cannot explicitly assign access to system user '{username}'.", 'danger')
            return False

        cur.execute("""
            INSERT INTO risk_access (risk_id, user_id, permission_level)
            VALUES (%s, %s, %s)
            ON CONFLICT (risk_id, user_id) DO UPDATE SET permission_level = EXCLUDED.permission_level;
        """, (risk_id, user_id, permission_level))
        conn.commit()
        if has_request_context():
            flash(f"Access for '{username}' ({permission_level}) added/updated successfully for this risk.", 'success')
        return True
    except Exception as e:
        conn.rollback()
        print(f"Error adding explicit access for risk {risk_id}, user {username}: {e}")
        if has_request_context():
            flash(f"Error adding explicit access: {e}", 'danger')
        return False
    finally:
        cur.close()
        conn.close()

def remove_explicit_risk_access(risk_id, user_id):
    """Removes explicit access for a user from a risk."""
    conn = get_db_connection()
    if conn is None: return False
    cur = conn.cursor()
    try:
        cur.execute("DELETE FROM risk_access WHERE risk_id = %s AND user_id = %s;", (risk_id, user_id))
        conn.commit()
        if has_request_context():
            flash("Explicit access removed successfully.", 'success')
        return True
    except Exception as e:
        conn.rollback()
        print(f"Error removing explicit access for risk {risk_id}, user {user_id}: {e}")
        if has_request_context():
            flash(f"Error removing explicit access: {e}", 'danger')
        return False
    finally:
        cur.close()
        conn.close()


# --- User Management Functions (Existing from previous turn) ---
def get_all_users_from_db():
    """Fetches all users from the database."""
    conn = get_db_connection()
    if conn is None: return []
    cur = conn.cursor(cursor_factory=psycopg2.extras.DictCursor)
    try:
        cur.execute("SELECT id, username, role FROM users ORDER BY username;")
        users = [dict(row) for row in cur.fetchall()]
        return users
    except Exception as e:
        print(f"Error fetching all users: {e}")
        return []
    finally:
        cur.close()
        conn.close()

def get_user_details_from_db(user_id):
    """Fetches a single user's details by ID."""
    conn = get_db_connection()
    if conn is None: return None
    cur = conn.cursor(cursor_factory=psycopg2.extras.DictCursor)
    try:
        cur.execute("SELECT id, username, role FROM users WHERE id = %s;", (user_id,))
        user = cur.fetchone()
        return dict(user) if user else None
    except Exception as e:
        print(f"Error fetching user details: {e}")
        return None
    finally:
        cur.close()
        conn.close()

def create_user_in_db(username, password, role):
    """Creates a new user in the database."""
    conn = get_db_connection()
    if conn is None: return False
    cur = conn.cursor()
    try:
        # Check if username already exists
        cur.execute("SELECT id FROM users WHERE username = %s;", (username,))
        if cur.fetchone():
            if has_request_context():
                flash(f"Username '{username}' already exists.", 'danger')
            return False

        password_hash = generate_password_hash(password)
        cur.execute(
            "INSERT INTO users (username, password_hash, role) VALUES (%s, %s, %s);",
            (username, password_hash, role)
        )
        conn.commit()
        if has_request_context():
            flash(f"User '{username}' created successfully!", 'success')
        return True
    except Exception as e:
        conn.rollback()
        print(f"Error creating user: {e}")
        if has_request_context():
            flash(f"Error creating user: {e}", 'danger')
        return False
    finally:
        cur.close()
        conn.close()

def update_user_in_db(user_id, username, new_password, new_role):
    """Updates an existing user in the database."""
    conn = get_db_connection()
    if conn is None: return False
    cur = conn.cursor()
    try:
        # Prevent changing username or role of 'admin' or 'License' user via this function
        cur.execute("SELECT username FROM users WHERE id = %s;", (user_id,))
        current_user_data = cur.fetchone()
        if current_user_data and (current_user_data[0] == 'admin' or current_user_data[0] == 'License'):
            if has_request_context():
                flash(f"Cannot modify system user '{current_user_data[0]}' via user management. Use License Management section for 'License'.", 'danger')
            return False

        # Check if new username already exists for another user
        cur.execute("SELECT id FROM users WHERE username = %s AND id != %s;", (username, user_id))
        if cur.fetchone():
            if has_request_context():
                flash(f"Username '{username}' already exists for another user.", 'danger')
            return False

        if new_password:
            password_hash = generate_password_hash(new_password)
            cur.execute(
                "UPDATE users SET username = %s, password_hash = %s, role = %s WHERE id = %s;",
                (username, password_hash, new_role, user_id)
            )
        else:
            cur.execute(
                "UPDATE users SET username = %s, role = %s WHERE id = %s;",
                (username, new_role, user_id)
            )
        conn.commit()
        if has_request_context():
            flash(f"User '{username}' updated successfully!", 'success')
        return True
    except Exception as e:
        conn.rollback()
        print(f"Error updating user: {e}")
        if has_request_context():
            flash(f"Error updating user: {e}", 'danger')
        return False
    finally:
        cur.close()
        conn.close()

def delete_user_from_db(user_id):
    """Deletes a user from the database."""
    conn = get_db_connection()
    if conn is None: return False
    cur = conn.cursor()
    try:
        # Prevent deleting 'admin' or 'License' user
        cur.execute("SELECT username FROM users WHERE id = %s;", (user_id,))
        user_to_delete = cur.fetchone()
        if user_to_delete and (user_to_delete[0] == 'admin' or user_to_delete[0] == 'License'):
            if has_request_context():
                flash(f"Cannot delete system user '{user_to_delete[0]}'.", 'danger')
            return False

        cur.execute("DELETE FROM users WHERE id = %s;", (user_id,))
        conn.commit()
        if has_request_context():
            flash("User deleted successfully!", 'success')
        return True
    except Exception as e:
        conn.rollback()
        print(f"Error deleting user: {e}")
        if has_request_context():
            flash(f"Error deleting user: {e}", 'danger')
        return False
    finally:
        cur.close()
        conn.close()


# --- User Management Routes (New) ---
# Renamed from user_management to manage_users to avoid potential conflicts
@app.route('/admin/users')
@login_required
@role_required('ADMINISTRATOR')
def manage_users(): # Renamed function
    """Displays the user management panel."""
    print("DEBUG: Accessing manage_users route.") # Debug print
    return render_template('admin_users.html', title='User Management', current_user=current_user, roles=['ADMINISTRATOR', 'EDITOR', 'VIEWER', 'LICENSE_MANAGER'])

@app.route('/api/users')
@login_required
@role_required('ADMINISTRATOR')
def api_get_users():
    """API endpoint to get all users."""
    users = get_all_users_from_db()
    return jsonify(users)

@app.route('/api/users/<int:user_id>')
@login_required
@role_required('ADMINISTRATOR')
def api_get_user(user_id):
    """API endpoint to get a single user's details."""
    user = get_user_details_from_db(user_id)
    if user:
        return jsonify(user)
    return jsonify({'error': 'User not found'}), 404

@app.route('/admin/users/add', methods=['POST'])
@login_required
@role_required('ADMINISTRATOR')
def add_user_route():
    """Handles adding a new user."""
    username = request.form['username']
    password = request.form['password']
    role = request.form['role']

    if not username or not password or not role:
        flash("Username, password, and role are required.", 'danger')
        return redirect(url_for('manage_users')) # Redirect to new endpoint name

    if create_user_in_db(username, password, role):
        pass # Flash message handled in function
    return redirect(url_for('manage_users')) # Redirect to new endpoint name

@app.route('/api/users/<int:user_id>', methods=['POST']) # Changed to POST for consistency with other updates
@login_required
@role_required('ADMINISTRATOR')
def api_edit_user(user_id): # New API endpoint for editing via fetch
    """API endpoint to edit a user."""
    username = request.json.get('username')
    new_password = request.json.get('password')
    role = request.json.get('role')

    if not username or not role:
        return jsonify({'success': False, 'message': "Username and role are required."}), 400

    if update_user_in_db(user_id, username, new_password, role):
        return jsonify({'success': True, 'message': f"User '{username}' updated successfully!"})
    else:
        # Error message is flashed by update_user_in_db
        return jsonify({'success': False, 'message': "Failed to update user. Check server logs."}), 500


@app.route('/admin/users/edit/<int:user_id>', methods=['POST']) # Keep this route for direct form submission fallback
@login_required
@role_required('ADMINISTRATOR')
def edit_user_route(): # Removed user_id from args as it's in URL
    """Handles editing an existing user (form submission fallback)."""
    # This route is less preferred now that frontend uses fetch for userForm submission
    # but kept as a fallback if JS fails or for direct POSTs.
    user_id = request.form.get('user_id') # Get from hidden input
    if not user_id:
        flash("User ID is missing for edit.", 'danger')
        return redirect(url_for('manage_users'))

    username = request.form['username']
    new_password = request.form.get('password') # Optional, only if changing
    role = request.form['role']

    if not username or not role:
        flash("Username and role are required.", 'danger')
        return redirect(url_for('manage_users'))

    if update_user_in_db(user_id, username, new_password, role):
        pass # Flash message handled in function
    return redirect(url_for('manage_users')) # Redirect to new endpoint name


@app.route('/admin/users/delete/<int:user_id>', methods=['POST'])
@login_required
@role_required('ADMINISTRATOR')
def delete_user_route(user_id):
    """Handles deleting a user."""
    if delete_user_from_db(user_id):
        pass # Flash message handled in function
    return redirect(url_for('manage_users')) # Redirect to new endpoint name


# --- API Endpoints for Risk Access Management (New) ---
@app.route('/api/risk/<int:risk_id>/access')
@login_required
def api_get_risk_access(risk_id):
    """API endpoint to get users with explicit access to a specific risk."""
    # Only admins can view this list
    if current_user.role != 'ADMINISTRATOR':
        return jsonify({'error': 'Unauthorized'}), 403
    
    access_users = get_risk_explicit_access(risk_id)
    return jsonify(access_users)

@app.route('/api/risk/<int:risk_id>/access/add', methods=['POST'])
@login_required
@role_required('ADMINISTRATOR') # Only admins can manage explicit access
def api_add_risk_access(risk_id):
    """API endpoint to add explicit access for a user to a risk."""
    username = request.json.get('username')
    permission_level = request.json.get('permission_level')

    if not username or not permission_level:
        return jsonify({'success': False, 'message': 'Missing username or permission level.'}), 400
    
    # Ensure permission level is valid
    if permission_level not in ['VIEWER', 'EDITOR']:
        return jsonify({'success': False, 'message': 'Invalid permission level.'}), 400

    conn = get_db_connection()
    if conn is None:
        return jsonify({'success': False, 'message': 'Database connection failed.'}), 500
    
    cur = conn.cursor()
    try:
        cur.execute("SELECT id FROM users WHERE username = %s;", (username,))
        user_data = cur.fetchone()
        if not user_data:
            return jsonify({'success': False, 'message': f"User '{username}' not found."}), 404
        user_id = user_data[0]

        # Prevent adding access for 'admin' or 'License' (they have implicit access/special role)
        if username == 'admin' or username == 'License':
            return jsonify({'success': False, 'message': f"Cannot explicitly assign access to system user '{username}'."}), 400

        cur.execute("""
            INSERT INTO risk_access (risk_id, user_id, permission_level)
            VALUES (%s, %s, %s)
            ON CONFLICT (risk_id, user_id) DO UPDATE SET permission_level = EXCLUDED.permission_level;
        """, (risk_id, user_id, permission_level))
        conn.commit()
        return jsonify({'success': True, 'message': f"Access for '{username}' ({permission_level}) added/updated successfully."})
    except Exception as e:
        conn.rollback()
        print(f"Error adding explicit access: {e}")
        return jsonify({'success': False, 'message': f"Error adding explicit access: {e}"}), 500
    finally:
        cur.close()
        conn.close()


@app.route('/api/risk/<int:risk_id>/access/remove', methods=['POST'])
@login_required
@role_required('ADMINISTRATOR') # Only admins can manage explicit access
def api_remove_risk_access(risk_id):
    """API endpoint to remove explicit access for a user from a risk."""
    user_id = request.json.get('user_id')

    if not user_id:
        return jsonify({'success': False, 'message': 'Missing user ID.'}), 400

    conn = get_db_connection()
    if conn is None:
        return jsonify({'success': False, 'message': 'Database connection failed.'}), 500
    cur = conn.cursor()
    try:
        cur.execute("DELETE FROM risk_access WHERE risk_id = %s AND user_id = %s;", (risk_id, user_id))
        conn.commit()
        if cur.rowcount > 0:
            return jsonify({'success': True, 'message': 'Explicit access removed successfully.'})
        else:
            return jsonify({'success': False, 'message': 'Explicit access not found for this user and risk.'}), 404
    except Exception as e:
        conn.rollback()
        print(f"Error removing explicit access: {e}")
        return jsonify({'success': False, 'message': f"Error removing explicit access: {e}"}), 500
    finally:
        cur.close()
        conn.close()


# --- Main ---
if __name__ == '__main__':
    # Initialize database tables on application start
    with app.app_context(): # This context is crucial for Flask extensions like Flask-Login to work during startup
        init_db()

        # Initial import of the provided CSV if the table is empty
        conn = get_db_connection()
        if conn:
            cur = conn.cursor()
            cur.execute("SELECT COUNT(*) FROM risk_items;")
            count = cur.fetchone()[0]
            cur.close()
            conn.close()

            if count == 0:
                print("Risk items table is empty. Attempting initial import from 'Risk.csv'...")
                # IMPORTANT: If your initial file is now an XLSX, update this path accordingly.
                # Example: initial_file_path = os.path.join(os.getcwd(), 'Risk.xlsx')
                initial_file_path = os.path.join(os.getcwd(), 'Risk.csv')
                if os.path.exists(initial_file_path):
                    # Pass is_initial_import=True to suppress flash messages
                    if clear_and_import_risks(initial_file_path, is_initial_import=True):
                        print("Initial import successful!")
                    else:
                        print("Initial import failed. Please check the file and database connection.")
                else:
                    print(f"File not found at {initial_file_path}. Please ensure it's in the same directory as app.py.")
            else:
                print(f"Risk items table already contains {count} records. Skipping initial import.")


    app.run(debug=True, host='0.0.0.0', port=app.port)
