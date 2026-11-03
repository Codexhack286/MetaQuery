# AdaptiveShop: Entity-Relationship (ER) Diagram Specification

**Project:** MetaQuery / AdaptiveDB (Experiential Learning DBMS Project)  
**Database Engine:** PostgreSQL 17  
**Application:** AdaptiveShop E-Commerce Workload  
**Document Purpose:** Complete specification, attribute classification, cardinality rules, and visual diagrams required to construct and defend the Entity-Relationship (ER) diagram.

---

## 1. System Overview & Domain Scope

AdaptiveShop serves as the realistic, transactional e-commerce engine powering the AdaptiveDB autonomous optimizer. It represents a **Third Normal Form (3NF)** relational database modeled for an enterprise retail business supporting multi-warehouse order fulfillment, product catalog management with dynamic JSONB metadata, multi-item customer carts, payments, and product review feedback.

### Key Architectural Characteristics
- **11 Normalized Relational Tables:** `customers`, `addresses`, `categories`, `suppliers`, `products`, `warehouses`, `inventory`, `orders`, `order_items`, `payments`, `reviews`.
- **Hybrid Relational + Semi-Structured Design:** Uses typed relational columns for transactional integrity and a `JSONB` document column (`products.metadata`) for extensible product specifications.
- **Controlled Denormalization:** `orders.total_amount` is maintained as a derived, cached total to demonstrate an explicit read-versus-write optimization tradeoff for high-frequency analytical queries.
- **Multi-Warehouse Inventory Resolution:** Many-to-Many inventory tracking resolved via an associative entity storing physical stock per warehouse location.

---

## 2. Visual ER Diagram (Crow's Foot Notation)

This diagram uses standard Crow's Foot notation and renders directly in GitHub, VS Code, and Markdown previewers:

```mermaid
erDiagram
    CUSTOMERS ||--o{ ADDRESSES : "has"
    CUSTOMERS ||--o{ ORDERS : "places"
    CUSTOMERS ||--o{ REVIEWS : "writes"
    ADDRESSES ||--o{ ORDERS : "shipped to"
    CATEGORIES ||--o{ PRODUCTS : "categorizes"
    SUPPLIERS ||--o{ PRODUCTS : "supplies"
    PRODUCTS ||--o{ INVENTORY : "stocked in"
    WAREHOUSES ||--o{ INVENTORY : "stores"
    ORDERS ||--|{ ORDER_ITEMS : "contains"
    PRODUCTS ||--o{ ORDER_ITEMS : "included in"
    ORDERS ||--|| PAYMENTS : "paid via"
    PRODUCTS ||--o{ REVIEWS : "receives"

    CUSTOMERS {
        int customer_id PK "SERIAL"
        string email UK "UNIQUE, NOT NULL"
        string name "NOT NULL"
    }

    ADDRESSES {
        int address_id PK "SERIAL"
        int customer_id FK "NOT NULL"
        string city "NOT NULL"
    }

    CATEGORIES {
        int category_id PK "SERIAL"
        string name "NOT NULL"
    }

    SUPPLIERS {
        int supplier_id PK "SERIAL"
        string name "NOT NULL"
    }

    PRODUCTS {
        int product_id PK "SERIAL"
        int category_id FK "NOT NULL"
        int supplier_id FK "NOT NULL"
        numeric price "NOT NULL, CHECK >= 0"
        jsonb metadata "Multivalued (name, sku)"
    }

    WAREHOUSES {
        int warehouse_id PK "SERIAL"
        string location "NOT NULL"
    }

    INVENTORY {
        int warehouse_id PK, FK "Composite PK"
        int product_id PK, FK "Composite PK"
        int stock_quantity "NOT NULL, CHECK >= 0"
    }

    ORDERS {
        int order_id PK "SERIAL"
        int customer_id FK "NOT NULL"
        int shipping_address_id FK "NULLable"
        numeric total_amount "NOT NULL, DEFAULT 0.00"
        timestamptz created_at "DEFAULT now()"
    }

    ORDER_ITEMS {
        int order_id PK, FK "Composite PK"
        int product_id PK, FK "Composite PK"
        int quantity "NOT NULL, CHECK > 0"
    }

    PAYMENTS {
        int payment_id PK "SERIAL"
        int order_id FK "NOT NULL"
        numeric amount "NOT NULL, CHECK >= 0"
        timestamptz paid_at "DEFAULT now()"
    }

    REVIEWS {
        int review_id PK "SERIAL"
        int customer_id FK "NOT NULL"
        int product_id FK "NOT NULL"
        int rating "NOT NULL, CHECK 1-5"
        timestamptz created_at "DEFAULT now()"
    }
```

---

## 3. Entity Classification & Detailed Attribute Dictionary

In DBMS academic design (Chen & Crow's Foot), attributes are classified into:
- **Key Attribute ($\underline{\text{Underlined}}$):** Uniquely identifies an entity occurrence.
- **Simple / Atomic Attribute:** Indivisible value.
- **Composite Attribute:** Logically composed of smaller sub-attributes.
- **Derived Attribute ($\text{Dashed Ellipse}$):** Computed from other attributes.
- **Multivalued Attribute ($\text{Double Ellipse}$):** Holds multiple values or document sub-keys.

| Entity | Entity Type | Attribute Name | Domain / Data Type | Attribute Category | Constraints & Details |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **CUSTOMERS** | Strong Entity | `customer_id` | `INTEGER (SERIAL)` | **Primary Key** | Surrogate key, Auto-incrementing |
| | | `email` | `VARCHAR / TEXT` | Candidate Key | Unique identifier for authentication (`UNIQUE, NOT NULL`) |
| | | `name` | `VARCHAR / TEXT` | Simple Attribute | Full legal/display name (`NOT NULL`) |
| **ADDRESSES** | Strong Entity | `address_id` | `INTEGER (SERIAL)` | **Primary Key** | Surrogate key, Auto-incrementing |
| | | `customer_id` | `INTEGER` | Foreign Key | References `CUSTOMERS(customer_id)` (`ON DELETE CASCADE`) |
| | | `city` | `VARCHAR / TEXT` | Simple Attribute | Delivery city name (`NOT NULL`) |
| **CATEGORIES** | Strong Entity | `category_id` | `INTEGER (SERIAL)` | **Primary Key** | Category identifier (`SERIAL`) |
| | | `name` | `VARCHAR / TEXT` | Simple Attribute | Category name (e.g. 'Electronics', 'Home') (`NOT NULL`) |
| **SUPPLIERS** | Strong Entity | `supplier_id` | `INTEGER (SERIAL)` | **Primary Key** | Vendor/Supplier identifier (`SERIAL`) |
| | | `name` | `VARCHAR / TEXT` | Simple Attribute | Supplier business name (`NOT NULL`) |
| **PRODUCTS** | Strong Entity | `product_id` | `INTEGER (SERIAL)` | **Primary Key** | Product SKU/Item identifier (`SERIAL`) |
| | | `category_id` | `INTEGER` | Foreign Key | References `CATEGORIES(category_id)` (`ON DELETE RESTRICT`) |
| | | `supplier_id` | `INTEGER` | Foreign Key | References `SUPPLIERS(supplier_id)` (`ON DELETE RESTRICT`) |
| | | `price` | `NUMERIC(10,2)` | Simple Attribute | Unit selling price (`NOT NULL, CHECK (price >= 0)`) |
| | | `metadata` | `JSONB` | **Multivalued / Composite** | Extensible document storing `{"name": "...", "sku": "..."}` |
| | | *`avg_rating`* | *`NUMERIC(3,2)`* | **Derived Attribute** | Calculated on the fly from `AVG(reviews.rating)` |
| | | *`total_stock`* | *`INTEGER`* | **Derived Attribute** | Calculated on the fly from `SUM(inventory.stock_quantity)` |
| **WAREHOUSES** | Strong Entity | `warehouse_id` | `INTEGER (SERIAL)` | **Primary Key** | Fulfillment center identifier |
| | | `location` | `VARCHAR / TEXT` | Simple Attribute | City/Hub location (`NOT NULL`) |
| **INVENTORY** | **Associative Entity** | `warehouse_id` | `INTEGER` | **Composite PK, FK** | References `WAREHOUSES(warehouse_id)` (`ON DELETE CASCADE`) |
| *(Stock Allocation)* | *(Resolves W:P N:M)* | `product_id` | `INTEGER` | **Composite PK, FK** | References `PRODUCTS(product_id)` (`ON DELETE CASCADE`) |
| | | `stock_quantity` | `INTEGER` | **Relationship Attribute** | Units on hand (`NOT NULL, CHECK (stock_quantity >= 0)`) |
| **ORDERS** | Strong Entity | `order_id` | `INTEGER (SERIAL)` | **Primary Key** | Order tracking identifier |
| | | `customer_id` | `INTEGER` | Foreign Key | References `CUSTOMERS(customer_id)` |
| | | `shipping_address_id` | `INTEGER` | Foreign Key | References `ADDRESSES(address_id)` |
| | | `total_amount` | `NUMERIC(12,2)` | **Derived (Denormalized)** | Precomputed order total = $\sum(\text{item price} \times \text{qty})$ |
| | | `created_at` | `TIMESTAMPTZ` | Simple Attribute | Order placement timestamp (`DEFAULT now()`) |
| **ORDER_ITEMS** | **Weak / Associative Entity** | `order_id` | `INTEGER` | **Composite PK, FK** | References `ORDERS(order_id)` (`ON DELETE CASCADE`) |
| *(Order Line Item)* | *(Resolves O:P N:M)* | `product_id` | `INTEGER` | **Composite PK, FK** | References `PRODUCTS(product_id)` |
| | | `quantity` | `INTEGER` | **Relationship Attribute** | Quantity purchased (`NOT NULL, CHECK (quantity > 0)`) |
| **PAYMENTS** | Strong Entity | `payment_id` | `INTEGER (SERIAL)` | **Primary Key** | Transaction identifier |
| | | `order_id` | `INTEGER` | Foreign Key | References `ORDERS(order_id)` (`ON DELETE CASCADE`) |
| | | `amount` | `NUMERIC(12,2)` | Simple Attribute | Settled currency amount (`NOT NULL, CHECK (amount >= 0)`) |
| | | `paid_at` | `TIMESTAMPTZ` | Simple Attribute | Payment capture timestamp (`DEFAULT now()`) |
| **REVIEWS** | Strong Entity | `review_id` | `INTEGER (SERIAL)` | **Primary Key** | Review log identifier |
| | | `customer_id` | `INTEGER` | Foreign Key | References `CUSTOMERS(customer_id)` (`ON DELETE CASCADE`) |
| | | `product_id` | `INTEGER` | Foreign Key | References `PRODUCTS(product_id)` (`ON DELETE CASCADE`) |
| | | `rating` | `INTEGER` | Simple Attribute | Star rating (`NOT NULL, CHECK (rating BETWEEN 1 AND 5)`) |
| | | `created_at` | `TIMESTAMPTZ` | Simple Attribute | Review posting timestamp (`DEFAULT now()`) |

---

## 4. Relationship Structural Constraints (Cardinality & Modality)

In formal DBMS notation, structural constraints are defined by **Cardinality Ratio** ($1:1$, $1:N$, $M:N$) and **Participation / Modality** (Total/Mandatory vs. Partial/Optional):

| Relationship Name | Connecting Entities | Cardinality Ratio | Entity 1 Participation | Entity 2 Participation | Structural (min, max) Notation | Description & Business Rules |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| **Has_Address** | `CUSTOMERS` $\leftrightarrow$ `ADDRESSES` | **1 : N** | Optional (0) | Mandatory (1) | `CUSTOMERS` (0, N)<br>`ADDRESSES` (1, 1) | A customer may register without an address initially; an address cannot exist without a parent customer. |
| **Places_Order** | `CUSTOMERS` $\leftrightarrow$ `ORDERS` | **1 : N** | Optional (0) | Mandatory (1) | `CUSTOMERS` (0, N)<br>`ORDERS` (1, 1) | A customer can place 0 or many orders; an order must belong to exactly one customer. |
| **Delivered_To** | `ORDERS` $\leftrightarrow$ `ADDRESSES` | **N : 1** | Mandatory (1) | Optional (0) | `ORDERS` (1, 1)<br>`ADDRESSES` (0, N) | An order must specify a delivery address; an address may have 0 or many historical shipments. |
| **Categorizes** | `CATEGORIES` $\leftrightarrow$ `PRODUCTS` | **1 : N** | Optional (0) | Mandatory (1) | `CATEGORIES` (0, N)<br>`PRODUCTS` (1, 1) | A category contains multiple catalog products; each product must belong to exactly one category. |
| **Supplies** | `SUPPLIERS` $\leftrightarrow$ `PRODUCTS` | **1 : N** | Optional (0) | Mandatory (1) | `SUPPLIERS` (0, N)<br>`PRODUCTS` (1, 1) | A supplier supplies multiple products; each product is sourced from exactly one supplier. |
| **Stores_Stock** | `WAREHOUSES` $\leftrightarrow$ `INVENTORY` | **1 : N** | Optional (0) | Mandatory (1) | `WAREHOUSES` (0, N)<br>`INVENTORY` (1, 1) | Resolves M:N between warehouses and products. A warehouse holds inventory records for products. |
| **Stocked_As** | `PRODUCTS` $\leftrightarrow$ `INVENTORY` | **1 : N** | Optional (0) | Mandatory (1) | `PRODUCTS` (0, N)<br>`INVENTORY` (1, 1) | A product may be stocked across multiple warehouses with separate inventory quantities. |
| **Includes_Item** | `ORDERS` $\leftrightarrow$ `ORDER_ITEMS` | **1 : N** | Mandatory (1) | Mandatory (1) | `ORDERS` (1, N)<br>`ORDER_ITEMS` (1, 1) | An order must contain at least 1 line item. Resolves M:N between orders and products. |
| **Ordered_In** | `PRODUCTS` $\leftrightarrow$ `ORDER_ITEMS` | **1 : N** | Optional (0) | Mandatory (1) | `PRODUCTS` (0, N)<br>`ORDER_ITEMS` (1, 1) | A product may appear in 0, 1, or many customer orders. |
| **Settled_By** | `ORDERS` $\leftrightarrow$ `PAYMENTS` | **1 : 1** | Optional (0) | Mandatory (1) | `ORDERS` (0, 1)<br>`PAYMENTS` (1, 1) | Each completed checkout generates exactly one payment record for the order amount. |
| **Writes_Review** | `CUSTOMERS` $\leftrightarrow$ `REVIEWS` | **1 : N** | Optional (0) | Mandatory (1) | `CUSTOMERS` (0, N)<br>`REVIEWS` (1, 1) | A customer can write reviews for purchased products; a review must belong to one customer. |
| **Rated_In** | `PRODUCTS` $\leftrightarrow$ `REVIEWS` | **1 : N** | Optional (0) | Mandatory (1) | `PRODUCTS` (0, N)<br>`REVIEWS` (1, 1) | A product can accumulate 0 to many customer reviews. |

---

## 5. Complete Physical DDL Schema (`schema.sql`)

The database schema includes complete integrity constraints, data validation rules, and secondary indexes designed for foreign keys and PostgreSQL query optimizer joins:

```sql
-- AdaptiveShop Normalized E-Commerce Relational Schema (3NF)
-- Supports PostgreSQL 14 - 18+

CREATE TABLE IF NOT EXISTS customers (
    customer_id SERIAL PRIMARY KEY,
    email TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS addresses (
    address_id SERIAL PRIMARY KEY,
    customer_id INT NOT NULL,
    city TEXT NOT NULL,
    FOREIGN KEY (customer_id) REFERENCES customers (customer_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS categories (
    category_id SERIAL PRIMARY KEY,
    name TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS suppliers (
    supplier_id SERIAL PRIMARY KEY,
    name TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS products (
    product_id SERIAL PRIMARY KEY,
    category_id INT NOT NULL,
    supplier_id INT NOT NULL,
    price NUMERIC NOT NULL CHECK (price >= 0),
    metadata JSONB,
    FOREIGN KEY (category_id) REFERENCES categories (category_id),
    FOREIGN KEY (supplier_id) REFERENCES suppliers (supplier_id)
);

CREATE TABLE IF NOT EXISTS warehouses (
    warehouse_id SERIAL PRIMARY KEY,
    location TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS inventory (
    warehouse_id INT NOT NULL,
    product_id INT NOT NULL,
    stock_quantity INT NOT NULL CHECK (stock_quantity >= 0),
    PRIMARY KEY (warehouse_id, product_id),
    FOREIGN KEY (warehouse_id) REFERENCES warehouses (warehouse_id) ON DELETE CASCADE,
    FOREIGN KEY (product_id) REFERENCES products (product_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS orders (
    order_id SERIAL PRIMARY KEY,
    customer_id INT NOT NULL,
    shipping_address_id INT REFERENCES addresses (address_id),
    total_amount NUMERIC NOT NULL DEFAULT 0.00 CHECK (total_amount >= 0),
    created_at TIMESTAMPTZ DEFAULT now(),
    FOREIGN KEY (customer_id) REFERENCES customers (customer_id)
);

CREATE TABLE IF NOT EXISTS order_items (
    order_id INT NOT NULL,
    product_id INT NOT NULL,
    quantity INT NOT NULL CHECK (quantity > 0),
    PRIMARY KEY (order_id, product_id),
    FOREIGN KEY (order_id) REFERENCES orders (order_id) ON DELETE CASCADE,
    FOREIGN KEY (product_id) REFERENCES products (product_id)
);

CREATE TABLE IF NOT EXISTS payments (
    payment_id SERIAL PRIMARY KEY,
    order_id INT NOT NULL,
    amount NUMERIC NOT NULL CHECK (amount >= 0),
    paid_at TIMESTAMPTZ DEFAULT now(),
    FOREIGN KEY (order_id) REFERENCES orders (order_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS reviews (
    review_id SERIAL PRIMARY KEY,
    customer_id INT NOT NULL,
    product_id INT NOT NULL,
    rating INT NOT NULL CHECK (rating BETWEEN 1 AND 5),
    created_at TIMESTAMPTZ DEFAULT now(),
    FOREIGN KEY (customer_id) REFERENCES customers (customer_id) ON DELETE CASCADE,
    FOREIGN KEY (product_id) REFERENCES products (product_id) ON DELETE CASCADE
);

-- Secondary Indexes for Query Optimizer & Foreign Key Join Efficiency
CREATE INDEX IF NOT EXISTS idx_addresses_customer_id ON addresses (customer_id);
CREATE INDEX IF NOT EXISTS idx_products_category_id ON products (category_id);
CREATE INDEX IF NOT EXISTS idx_products_supplier_id ON products (supplier_id);
CREATE INDEX IF NOT EXISTS idx_inventory_product_id ON inventory (product_id);
CREATE INDEX IF NOT EXISTS idx_orders_customer_id ON orders (customer_id);
CREATE INDEX IF NOT EXISTS idx_orders_shipping_address_id ON orders (shipping_address_id);
CREATE INDEX IF NOT EXISTS idx_orders_created_at ON orders (created_at);
CREATE INDEX IF NOT EXISTS idx_order_items_product_id ON order_items (product_id);
CREATE INDEX IF NOT EXISTS idx_payments_order_id ON payments (order_id);
CREATE INDEX IF NOT EXISTS idx_reviews_product_id ON reviews (product_id);
CREATE INDEX IF NOT EXISTS idx_reviews_customer_id ON reviews (customer_id);
```

---

## 6. How to Draw This Diagram in Tools (Draw.io, Lucidchart, StarUML)

If you are drawing this diagram for an assignment, submission report, or presentation slide, follow these exact conventions:

### A. Chen's ER Notation (Traditional Academic Style)
1. **Entities:** Draw as **Rectangles** with capital names (`CUSTOMERS`, `ORDERS`, `PRODUCTS`, etc.).
2. **Weak / Associative Entities:** Draw as **Double Rectangles** (`ORDER_ITEMS`, `INVENTORY`).
3. **Relationships:** Draw as **Diamonds** with active verbs (`Places`, `Contains`, `Supplies`).
   - Identifying relationships for weak entities use a **Double Diamond**.
4. **Attributes:** Draw as **Ovals / Ellipses** linked by straight lines:
   - **Primary Key:** Underline the name (`customer_id`, `product_id`).
   - **Multivalued:** Double oval for `metadata`.
   - **Derived:** Dashed oval for `total_amount`, `avg_rating`.
5. **Cardinality Lines:**
   - Put **1** or **N** / **M** on the lines connecting entities to diamonds.
   - For total participation (mandatory), draw a **Double Line** (e.g. between `ORDERS` and `ORDER_ITEMS`).

### B. Crow's Foot Notation (Modern Relational / Software Style)
Use standard table boxes with separated header for PK, body for attributes, and standard line ends:
- **`||` (One and only one):** e.g., `ORDERS` to `CUSTOMERS` (every order belongs to exactly 1 customer).
- **`o|` (Zero or one):** e.g., `ORDERS` to `ADDRESSES` (if shipping address is optional).
- **`|<` (One or more):** e.g., `ORDERS` to `ORDER_ITEMS` (an order must have at least 1 item).
- **`o<` (Zero or more):** e.g., `CUSTOMERS` to `ORDERS` (a customer may have 0 orders).

---

## 7. Common DBMS Project Defense / Viva Questions

| Defense Question | Recommended Answer |
| :--- | :--- |
| **Q1: What Normal Form is this schema in?** | The schema is in **Third Normal Form (3NF)**. Every non-key attribute is non-transitively dependent on the primary key. `Order.shipping_address_id` links to a separate `addresses` table rather than embedding free text, eliminating update anomalies. |
| **Q2: Why is `orders.total_amount` stored if it's derived?** | This is a deliberate, documented **controlled denormalization tradeoff**. High-frequency reporting queries (e.g. `customer_spending`, `sales_trend`) avoid executing an expensive $N$-way join across `order_items` and `products` just to aggregate sales totals. Integrity is maintained via transactional atomic writes in `order_service.place_order`. |
| **Q3: Why are composite keys used for `order_items` and `inventory`?** | Both are associative entities resolving Many-to-Many relationships. Composite keys `(order_id, product_id)` and `(warehouse_id, product_id)` enforce uniqueness at the database level—preventing duplicate line items or multiple stock records for the same product in the same warehouse without needing synthetic surrogate keys. |
| **Q4: Why does a JSONB column (`products.metadata`) exist in a relational schema?** | It showcases a **hybrid relational + document DBMS design**. Core transactional fields (`price`, `category_id`, `supplier_id`) require strict relational constraints and indexing. Product catalog attributes (SKU, brand, specifications) vary wildly between categories (e.g., clothing sizing vs. electronics wattage), making semi-structured `JSONB` ideal without schema pollution. |
| **Q5: Why did you add secondary indexes on foreign keys?** | PostgreSQL automatically builds B-tree indexes for `PRIMARY KEY` and `UNIQUE` constraints, but **not for foreign keys**. Without secondary indexes on `order_items(product_id)` or `orders(customer_id)`, joins and analytical queries like `revenue_by_category` trigger full sequential table scans, degrading optimizer choices. |
