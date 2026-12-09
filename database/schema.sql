-- =====================================================================
-- Digital Bus Pass System — MySQL schema (reference)
-- The Flask app creates these tables automatically on first run
-- (db.create_all()). Use this file if you prefer to create the database
-- by hand, or to document the design in your project report.
-- =====================================================================

CREATE DATABASE IF NOT EXISTS digital_bus_pass CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE digital_bus_pass;

-- 1. Students -----------------------------------------------------------
CREATE TABLE students (
  id                  INT AUTO_INCREMENT PRIMARY KEY,
  name                VARCHAR(120) NOT NULL,
  email               VARCHAR(150) NOT NULL UNIQUE,
  mobile              VARCHAR(15)  NOT NULL,
  password_hash       VARCHAR(255) NOT NULL,
  college_name        VARCHAR(200),
  college_student_id  VARCHAR(50),
  course              VARCHAR(100),
  year_of_study       VARCHAR(20),
  gender              VARCHAR(20),
  dob                 DATE,
  address             VARCHAR(300),
  is_active           BOOLEAN NOT NULL DEFAULT TRUE,
  created_at          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- 2. Admin --------------------------------------------------------------
CREATE TABLE admins (
  id             INT AUTO_INCREMENT PRIMARY KEY,
  username       VARCHAR(60)  NOT NULL UNIQUE,
  name           VARCHAR(120) NOT NULL,
  email          VARCHAR(150) NOT NULL UNIQUE,
  password_hash  VARCHAR(255) NOT NULL,
  created_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- 3. BusRoutes ----------------------------------------------------------
-- A NULL fare means that validity option is not offered on the route.
CREATE TABLE bus_routes (
  id              INT AUTO_INCREMENT PRIMARY KEY,
  route_number    VARCHAR(20)  NOT NULL UNIQUE,
  start_point     VARCHAR(120) NOT NULL,
  destination     VARCHAR(120) NOT NULL,
  via             VARCHAR(300),
  distance_km     FLOAT,
  fare_monthly    DECIMAL(10,2),
  fare_quarterly  DECIMAL(10,2),
  fare_yearly     DECIMAL(10,2),
  is_active       BOOLEAN NOT NULL DEFAULT TRUE,
  created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- 4. Applications -------------------------------------------------------
CREATE TABLE applications (
  id                  INT AUTO_INCREMENT PRIMARY KEY,
  app_code            VARCHAR(30)  NOT NULL UNIQUE,
  student_id          INT NOT NULL,
  route_id            INT NOT NULL,
  applicant_name      VARCHAR(120) NOT NULL,
  college_name        VARCHAR(200) NOT NULL,
  college_student_id  VARCHAR(50)  NOT NULL,
  course              VARCHAR(100),
  year_of_study       VARCHAR(20),
  start_location      VARCHAR(120) NOT NULL,
  destination         VARCHAR(120) NOT NULL,
  validity            VARCHAR(20)  NOT NULL,          -- Monthly / Quarterly / Yearly
  pass_type           VARCHAR(30)  NOT NULL,          -- Regular / Concession / Express
  amount              DECIMAL(10,2),
  status              VARCHAR(20)  NOT NULL DEFAULT 'Pending',  -- Pending / Approved / Rejected
  admin_remarks       VARCHAR(500),
  submitted_at        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  reviewed_at         DATETIME,
  reviewed_by         INT,
  INDEX ix_applications_student (student_id),
  INDEX ix_applications_status (status),
  CONSTRAINT fk_app_student  FOREIGN KEY (student_id)  REFERENCES students(id)   ON DELETE CASCADE,
  CONSTRAINT fk_app_route    FOREIGN KEY (route_id)    REFERENCES bus_routes(id),
  CONSTRAINT fk_app_reviewer FOREIGN KEY (reviewed_by) REFERENCES admins(id)
) ENGINE=InnoDB;

-- 5. Documents ----------------------------------------------------------
-- Files are stored on disk under instance/uploads/ with random names;
-- this table links each file to its application.
CREATE TABLE documents (
  id              INT AUTO_INCREMENT PRIMARY KEY,
  application_id  INT NOT NULL,
  doc_type        VARCHAR(30)  NOT NULL,     -- college_id / identity_proof / photo / other
  original_name   VARCHAR(255) NOT NULL,
  stored_name     VARCHAR(255) NOT NULL UNIQUE,
  mime_type       VARCHAR(100),
  size_bytes      INT,
  uploaded_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  INDEX ix_documents_application (application_id),
  CONSTRAINT fk_doc_application FOREIGN KEY (application_id) REFERENCES applications(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- 6. BusPasses ----------------------------------------------------------
CREATE TABLE bus_passes (
  id              INT AUTO_INCREMENT PRIMARY KEY,
  pass_code       VARCHAR(30) NOT NULL UNIQUE,
  application_id  INT NOT NULL UNIQUE,
  student_id      INT NOT NULL,
  route_id        INT NOT NULL,
  issue_date      DATE NOT NULL,
  expiry_date     DATE NOT NULL,
  status          VARCHAR(20) NOT NULL DEFAULT 'Active',   -- Active / Suspended / Cancelled / Expired
  verify_token    VARCHAR(64) NOT NULL UNIQUE,             -- encoded in the QR verification URL
  created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  INDEX ix_passes_student (student_id),
  CONSTRAINT fk_pass_application FOREIGN KEY (application_id) REFERENCES applications(id) ON DELETE CASCADE,
  CONSTRAINT fk_pass_student     FOREIGN KEY (student_id)     REFERENCES students(id)     ON DELETE CASCADE,
  CONSTRAINT fk_pass_route       FOREIGN KEY (route_id)       REFERENCES bus_routes(id)
) ENGINE=InnoDB;

-- 7. Notifications ------------------------------------------------------
CREATE TABLE notifications (
  id          INT AUTO_INCREMENT PRIMARY KEY,
  student_id  INT NOT NULL,
  title       VARCHAR(150) NOT NULL,
  message     VARCHAR(500) NOT NULL,
  kind        VARCHAR(20) DEFAULT 'info',     -- info / success / warning / danger
  link        VARCHAR(255),
  is_read     BOOLEAN NOT NULL DEFAULT FALSE,
  created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  INDEX ix_notifications_student (student_id),
  CONSTRAINT fk_note_student FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- 8. Payments ------------------------------------------------------------
-- One row per payment attempt. The pass is issued only when a row reaches 'Paid'.
CREATE TABLE payments (
  id                   INT AUTO_INCREMENT PRIMARY KEY,
  receipt_no           VARCHAR(30) NOT NULL UNIQUE,
  application_id       INT NOT NULL,
  student_id           INT NOT NULL,
  amount               DECIMAL(10,2) NOT NULL,
  currency             VARCHAR(3) NOT NULL DEFAULT 'INR',
  provider             VARCHAR(20) NOT NULL,          -- razorpay / test / counter
  provider_order_id    VARCHAR(64) UNIQUE,            -- Razorpay order_id
  provider_payment_id  VARCHAR(64),                   -- Razorpay payment_id / counter reference
  method               VARCHAR(30),                   -- upi / card / netbanking / wallet / cash
  status               VARCHAR(20) NOT NULL DEFAULT 'Created',   -- Created / Paid / Failed
  failure_reason       VARCHAR(300),
  recorded_by          INT,                           -- admin who recorded a counter payment
  created_at           DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  paid_at              DATETIME,
  INDEX ix_payments_application (application_id),
  INDEX ix_payments_student (student_id),
  CONSTRAINT fk_pay_application FOREIGN KEY (application_id) REFERENCES applications(id) ON DELETE CASCADE,
  CONSTRAINT fk_pay_student     FOREIGN KEY (student_id)     REFERENCES students(id)     ON DELETE CASCADE,
  CONSTRAINT fk_pay_admin       FOREIGN KEY (recorded_by)    REFERENCES admins(id)
) ENGINE=InnoDB;

-- (Extra) Contact messages from the landing page -------------------------
CREATE TABLE contact_messages (
  id          INT AUTO_INCREMENT PRIMARY KEY,
  name        VARCHAR(120) NOT NULL,
  email       VARCHAR(150) NOT NULL,
  subject     VARCHAR(200),
  message     TEXT NOT NULL,
  is_read     BOOLEAN NOT NULL DEFAULT FALSE,
  created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- The default admin (admin / Admin@123), a demo student and six sample routes
-- are inserted by the application on first start, with properly hashed
-- passwords. Change the admin password before any real deployment.
