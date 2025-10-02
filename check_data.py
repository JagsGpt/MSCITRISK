import psycopg2
import pandas as pd

# Connect to database
conn = psycopg2.connect(
    host='localhost',
    database='ERM_DB',
    user='postgres',
    password='vicit',
    port='5432'
)

cur = conn.cursor()

# Get table structure
print("=== RISK ITEMS TABLE STRUCTURE ===")
cur.execute("SELECT column_name, data_type FROM information_schema.columns WHERE table_name = 'risk_items' ORDER BY ordinal_position")
columns = cur.fetchall()
for col in columns:
    print(f"{col[0]}: {col[1]}")

# Get data count
print("\n=== DATA SUMMARY ===")
cur.execute("SELECT COUNT(*) FROM risk_items")
total_count = cur.fetchone()[0]
print(f"Total risks: {total_count}")

# Get sample data
print("\n=== SAMPLE DATA ===")
cur.execute('SELECT "Risk Number", "Risk Name", "Impact", "Likelihood", "Inherent Exposure", "Risk Category (As per the approved RAT)" FROM risk_items LIMIT 5')
sample_data = cur.fetchall()
for row in sample_data:
    print(f"Risk: {row[0]} | Name: {row[1]} | Impact: {row[2]} | Likelihood: {row[3]} | Exposure: {row[4]} | Category: {row[5]}")

# Check Impact and Likelihood ranges
print("\n=== IMPACT AND LIKELIHOOD ANALYSIS ===")
cur.execute('SELECT MIN("Impact"), MAX("Impact"), MIN("Likelihood"), MAX("Likelihood") FROM risk_items WHERE "Impact" IS NOT NULL AND "Likelihood" IS NOT NULL')
ranges = cur.fetchone()
print(f"Impact range: {ranges[0]} to {ranges[1]}")
print(f"Likelihood range: {ranges[2]} to {ranges[3]}")

# Check unique categories
print("\n=== RISK CATEGORIES ===")
cur.execute('SELECT DISTINCT "Risk Category (As per the approved RAT)" FROM risk_items WHERE "Risk Category (As per the approved RAT)" IS NOT NULL')
categories = cur.fetchall()
for cat in categories:
    print(f"- {cat[0]}")

# Check status distribution
print("\n=== STATUS DISTRIBUTION ===")
cur.execute('SELECT "Status", COUNT(*) FROM risk_items WHERE "Status" IS NOT NULL GROUP BY "Status"')
statuses = cur.fetchall()
for status in statuses:
    print(f"- {status[0]}: {status[1]} risks")

conn.close()