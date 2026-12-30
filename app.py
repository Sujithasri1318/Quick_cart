
import os
import sqlite3
import threading
import time
from datetime import datetime

import serial
from flask import Flask, render_template, jsonify
from flask_socketio import SocketIO


# ── Flask Configuration ───────────────────────────────────

app = Flask(__name__)
app.config['SECRET_KEY'] = 'smarttrolley'

socketio = SocketIO(app, cors_allowed_origins="*")


# ── Project Configuration ─────────────────────────────────

SERIAL_PORT = 'COM3'
BAUD_RATE = 115200

DB_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    'products.db'
)

RESET_UID = '24E5DB06'


# ── Product Information ───────────────────────────────────

PRODUCTS = [
    ('EA7EDB06', 'Eggs (10)', 70, '🥚', 'Dairy & Eggs'),
    ('47C8E106', 'Egg Puff', 25, '🥐', 'Bakery'),
    ('B645DD06', 'Rice 1Kg', 60, '🍚', 'Grains & Staples'),
    ('9604DB06', 'Good Day Biscuit', 20, '🍪', 'Snacks'),
    ('E704E206', 'Chocolate Cake', 350, '🎂', 'Bakery'),
    ('746CE206', 'Onion', 35, '🧅', 'Vegetables'),
    ('6346E006', 'Toor Dal 1Kg', 120, '🫘', 'Grains & Staples'),
    ('A9E1E106', 'Pasta 500g', 50, '🍝', 'Grains & Staples'),
    ('A37CDB06', 'Tomato', 40, '🍅', 'Vegetables'),
    ('F46BB762', 'Oreo', 30, '🍫', 'Snacks'),
    ('74A2F162', 'Pepsi', 40, '🥤', 'Beverages'),
    ('242F4863', 'Lays', 20, '🍟', 'Snacks'),
    ('F426CB62', 'Maggi', 15, '🍜', 'Instant Food'),
]


# ── Database Functions ────────────────────────────────────

def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():

    conn = get_db()

    conn.executescript('''
        CREATE TABLE IF NOT EXISTS products (
            uid TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            price REAL NOT NULL,
            emoji TEXT DEFAULT '🛒',
            category TEXT DEFAULT 'General'
        );

        CREATE TABLE IF NOT EXISTS cart (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            uid TEXT NOT NULL,
            name TEXT NOT NULL,
            price REAL NOT NULL,
            scanned_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS scan_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            uid TEXT NOT NULL,
            status TEXT NOT NULL,
            detail TEXT,
            timestamp TEXT NOT NULL
        );
    ''')

    # Insert products without deleting existing database data.
    conn.executemany(
        '''
        INSERT INTO products (uid, name, price, emoji, category)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(uid) DO UPDATE SET
            name = excluded.name,
            price = excluded.price,
            emoji = excluded.emoji,
            category = excluded.category
        ''',
        PRODUCTS
    )

    conn.commit()
    conn.close()

    print('Database initialized successfully.')


def log_scan(conn, uid, status, detail):

    conn.execute(
        '''
        INSERT INTO scan_log (uid, status, detail, timestamp)
        VALUES (?, ?, ?, ?)
        ''',
        (
            uid,
            status,
            detail,
            datetime.now().strftime('%H:%M:%S')
        )
    )


# ── Process RFID Scan ─────────────────────────────────────

def process_scan(uid):

    uid = uid.upper().strip()

    now = datetime.now().strftime('%H:%M:%S')

    if not uid:
        return

    conn = get_db()

    try:

        # Reset card
        if uid == RESET_UID:

            conn.execute('DELETE FROM cart')

            log_scan(
                conn,
                uid,
                'reset',
                'Cart cleared'
            )

            conn.commit()

            socketio.emit(
                'cart_reset',
                {'time': now}
            )

            print('[RESET] Cart cleared')

            return

        # Check duplicate card
        existing = conn.execute(
            'SELECT id FROM cart WHERE uid = ?',
            (uid,)
        ).fetchone()

        if existing:

            product = conn.execute(
                'SELECT name FROM products WHERE uid = ?',
                (uid,)
            ).fetchone()

            name = product['name'] if product else uid

            log_scan(
                conn,
                uid,
                'duplicate',
                name
            )

            conn.commit()

            socketio.emit(
                'duplicate_scan',
                {
                    'uid': uid,
                    'name': name,
                    'time': now
                }
            )

            print(f'[DUPLICATE] {name}')

            return

        # Find product using RFID UID
        product = conn.execute(
            '''
            SELECT name, price, emoji, category
            FROM products
            WHERE uid = ?
            ''',
            (uid,)
        ).fetchone()

        # Unknown card
        if not product:

            log_scan(
                conn,
                uid,
                'unknown',
                'Unknown tag'
            )

            conn.commit()

            socketio.emit(
                'unknown_card',
                {
                    'uid': uid,
                    'time': now
                }
            )

            print(f'[UNKNOWN] {uid}')

            return

        # Product details
        name = product['name']
        price = product['price']
        emoji = product['emoji']
        category = product['category']

        # Add product to cart
        conn.execute(
            '''
            INSERT INTO cart (uid, name, price, scanned_at)
            VALUES (?, ?, ?, ?)
            ''',
            (uid, name, price, now)
        )

        log_scan(
            conn,
            uid,
            'added',
            f'{name} Rs.{price}'
        )

        conn.commit()

        # Calculate bill
        total = conn.execute(
            'SELECT COALESCE(SUM(price), 0) FROM cart'
        ).fetchone()[0]

        count = conn.execute(
            'SELECT COUNT(*) FROM cart'
        ).fetchone()[0]

        item = {
            'uid': uid,
            'name': name,
            'price': price,
            'emoji': emoji,
            'category': category,
            'scanned_at': now
        }

        # Send product information to website
        socketio.emit(
            'item_added',
            {
                'item': item,
                'total': total,
                'count': count
            }
        )

        print(
            f'[ADDED] {emoji} {name} - Rs.{price} '
            f'(Total: Rs.{total})'
        )

    finally:
        conn.close()


# ── ESP32 Serial Reader ───────────────────────────────────

def serial_reader():

    print('Starting ESP32 serial reader...')

    while True:

        ser = None

        try:

            ser = serial.Serial(
                port=SERIAL_PORT,
                baudrate=BAUD_RATE,
                timeout=1
            )

            # Allow ESP32 to restart after serial connection.
            time.sleep(2)

            print(f'[SERIAL] Connected to {SERIAL_PORT}')

            socketio.emit(
                'scanner_status',
                {'connected': True}
            )

            while True:

                line = ser.readline().decode(
                    'utf-8',
                    errors='ignore'
                ).strip()

                if not line:
                    continue

                print(f'[SERIAL DATA] {line}')

                if line.startswith('SCAN:'):

                    uid = line[5:].strip()

                    if uid:
                        print(f'[SCAN] {uid}')
                        process_scan(uid)

                elif line == 'READY':

                    print('[SERIAL] RFID reader ready')

                    socketio.emit(
                        'scanner_status',
                        {'connected': True}
                    )

                elif line.startswith('ERROR:'):

                    print(f'[ESP32 ERROR] {line}')

        except serial.SerialException as e:

            print(f'[SERIAL ERROR] {e}')

            socketio.emit(
                'scanner_status',
                {'connected': False}
            )

        except Exception as e:

            print(f'[ERROR] {e}')

            socketio.emit(
                'scanner_status',
                {'connected': False}
            )

        finally:

            if ser and ser.is_open:
                ser.close()

        print(f'[SERIAL] Retrying {SERIAL_PORT} in 3 seconds...')

        time.sleep(3)


# ── Website Routes ────────────────────────────────────────

@app.route('/')
def index():

    return render_template('index.html')


@app.route('/api/products')
def api_products():

    conn = get_db()

    try:

        rows = conn.execute(
            '''
            SELECT uid, name, price, emoji, category
            FROM products
            ORDER BY category, name
            '''
        ).fetchall()

        return jsonify([dict(row) for row in rows])

    finally:
        conn.close()


@app.route('/api/cart')
def api_cart():

    conn = get_db()

    try:

        rows = conn.execute(
            '''
            SELECT
                c.uid,
                c.name,
                c.price,
                c.scanned_at,
                p.emoji,
                p.category
            FROM cart c
            LEFT JOIN products p ON c.uid = p.uid
            ORDER BY c.id
            '''
        ).fetchall()

        items = [dict(row) for row in rows]

        total = sum(item['price'] for item in items)

        return jsonify({
            'items': items,
            'total': total,
            'count': len(items)
        })

    finally:
        conn.close()


@app.route('/api/cart/reset', methods=['POST'])
def api_cart_reset():

    conn = get_db()

    try:

        conn.execute('DELETE FROM cart')

        now = datetime.now().strftime('%H:%M:%S')

        log_scan(
            conn,
            RESET_UID,
            'reset',
            'Cart cleared (manual)'
        )

        conn.commit()

        socketio.emit(
            'cart_reset',
            {'time': now}
        )

        return jsonify({'status': 'reset'})

    finally:
        conn.close()


@app.route('/api/scan-log')
def api_scan_log():

    conn = get_db()

    try:

        rows = conn.execute(
            '''
            SELECT uid, status, detail, timestamp
            FROM scan_log
            ORDER BY id DESC
            LIMIT 20
            '''
        ).fetchall()

        return jsonify([dict(row) for row in rows])

    finally:
        conn.close()


# ── Error Handling ────────────────────────────────────────

@app.errorhandler(404)
def not_found(error):

    return jsonify({
        'status': 'error',
        'message': 'Not found'
    }), 404


@app.errorhandler(500)
def server_error(error):

    return jsonify({
        'status': 'error',
        'message': 'Internal server error'
    }), 500


# ── Start Application ─────────────────────────────────────

if __name__ == '__main__':

    init_db()

    print()
    print('======================================')
    print('     SmartMart Trolley Server v2.0')
    print('     http://127.0.0.1:5000')
    print('======================================')
    print()

    # Start ESP32 serial reader in background.
    thread = threading.Thread(
        target=serial_reader,
        daemon=True
    )

    thread.start()

    # Start Flask website.
    socketio.run(
        app,
        host='0.0.0.0',
        port=5000,
        debug=False,
        allow_unsafe_werkzeug=True
    )
