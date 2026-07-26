import mysql.connector

def get_db_connection():
    return mysql.connector.connect(
        host="localhost",
        user="root",
        password="Vivek@29",  # Enter your MySQL password here if you have one
        database="mechanic_service5",
        buffered=True
    )