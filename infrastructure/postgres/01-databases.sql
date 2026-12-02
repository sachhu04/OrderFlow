\getenv orders_pw ORDERS_PASSWORD
\getenv inventory_pw INVENTORY_PASSWORD
\getenv payments_pw PAYMENTS_PASSWORD
CREATE ROLE orders LOGIN PASSWORD :'orders_pw';
CREATE ROLE inventory LOGIN PASSWORD :'inventory_pw';
CREATE ROLE payments LOGIN PASSWORD :'payments_pw';
CREATE DATABASE orders OWNER orders;
CREATE DATABASE inventory OWNER inventory;
CREATE DATABASE payments OWNER payments;
REVOKE ALL ON DATABASE orders, inventory, payments FROM PUBLIC;
GRANT CONNECT ON DATABASE orders TO orders;
GRANT CONNECT ON DATABASE inventory TO inventory;
GRANT CONNECT ON DATABASE payments TO payments;
