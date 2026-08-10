import sqlalchemy

engine = sqlalchemy.create_engine('mysql+pymysql://root:@localhost/')
with engine.connect() as conn:
    conn.execute(sqlalchemy.text("CREATE DATABASE IF NOT EXISTS creatorhub"))
    print("Database 'creatorhub' created or already exists.")
