
import sqlite3
con = sqlite3.connect("stockwise_data/stockwise.db")
con.executescript("""
DELETE FROM movements;
DELETE FROM price_history;
DELETE FROM products;
DELETE FROM sqlite_sequence WHERE name IN ('movements','price_history','products');
""")
con.commit()
con.close()
