from app import create_app, db
from sqlalchemy import text, inspect

app = create_app()


def migrate():
    with app.app_context():
        inspector = inspect(db.engine)

        # ── Order table: add any missing columns ──
        order_columns = [col['name'] for col in inspector.get_columns('order')]
        order_cols = {
            'tx_hash': "VARCHAR(200) DEFAULT ''",
            'items': "TEXT DEFAULT ''",
            'full_name': "VARCHAR(120) DEFAULT ''",
            'phone': "VARCHAR(40) DEFAULT ''",
            'address': "TEXT DEFAULT ''",
            'city': "VARCHAR(100) DEFAULT ''",
            'state': "VARCHAR(100) DEFAULT ''",
            'zip_code': "VARCHAR(20) DEFAULT ''",
            'country': "VARCHAR(100) DEFAULT ''",
        }
        with db.engine.connect() as conn:
            for col, ddl in order_cols.items():
                if col not in order_columns:
                    conn.execute(text(f'ALTER TABLE "order" ADD COLUMN {col} {ddl}'))
                    conn.commit()
                    print(f'Added {col} column to order')

        # ── Product table: add any missing columns ──
        product_columns = [col['name'] for col in inspector.get_columns('product')]
        with db.engine.connect() as conn:
            if 'images' not in product_columns:
                conn.execute(text("ALTER TABLE product ADD COLUMN images TEXT DEFAULT ''"))
                conn.commit()
                print('Added images column to product')

        # ── Widen any text column that is still length-limited ──
        # Long values (image URL lists, descriptions, addresses) need TEXT.
        widen_targets = {
            'product': ['images', 'description', 'name', 'category'],
            'order': ['items', 'address', 'tx_hash', 'full_name', 'phone'],
        }
        with db.engine.connect() as conn:
            for table, cols in widen_targets.items():
                existing = {c['name']: c for c in inspector.get_columns(table)}
                for col in cols:
                    if col not in existing:
                        continue
                    if existing[col]['type'].__class__.__name__ in ('VARCHAR', 'String') \
                            and col in ('images', 'description', 'items', 'address'):
                        conn.execute(text(
                            f'ALTER TABLE "{table}" ALTER COLUMN {col} TYPE TEXT'
                        ))
                        conn.commit()
                        print(f'Widened {table}.{col} to TEXT')

        print('Migration complete!')


migrate()

if __name__ == '__main__':
    app.run(debug=True)
