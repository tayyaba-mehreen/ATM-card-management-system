-- Drop tables if they exist to allow clean re-initialization
DROP TABLE IF EXISTS Transactions CASCADE;
DROP TABLE IF EXISTS ATM_Cards CASCADE;
DROP TABLE IF EXISTS Customers CASCADE;

-- Table 1: Customers
CREATE TABLE Customers (
    Customer_ID SERIAL PRIMARY KEY,
    Full_Name VARCHAR(100) NOT NULL,
    Father_Name VARCHAR(100) NOT NULL,
    CNIC VARCHAR(20) UNIQUE NOT NULL,
    Phone_Number VARCHAR(20) NOT NULL,
    Email VARCHAR(120) UNIQUE NOT NULL,
    Address TEXT NOT NULL,
    Date_Of_Birth DATE NOT NULL,
    Account_Number VARCHAR(30) UNIQUE NOT NULL,
    Account_Type VARCHAR(30) NOT NULL CHECK (Account_Type IN ('Savings', 'Current', 'Salary', 'Fixed Deposit')),
    Account_Balance NUMERIC(15, 2) NOT NULL DEFAULT 0.00 CHECK (Account_Balance >= 0),
    Account_Status VARCHAR(20) NOT NULL DEFAULT 'Active' CHECK (Account_Status IN ('Active', 'Inactive', 'Frozen')),
    Created_At TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Table 2: ATM_Cards
CREATE TABLE ATM_Cards (
    Card_ID SERIAL PRIMARY KEY,
    Customer_ID INTEGER NOT NULL REFERENCES Customers(Customer_ID) ON DELETE CASCADE,
    Card_Number VARCHAR(255) NOT NULL,
    Card_Last4 CHAR(4) NOT NULL,
    Card_Type VARCHAR(20) NOT NULL CHECK (Card_Type IN ('Debit', 'Credit')),
    Issue_Date DATE NOT NULL,
    Expiry_Date DATE NOT NULL,
    Card_Status VARCHAR(20) NOT NULL DEFAULT 'Active' CHECK (Card_Status IN ('Active', 'Blocked', 'Expired')),
    Daily_Withdrawal_Limit NUMERIC(12, 2) NOT NULL DEFAULT 50000.00 CHECK (Daily_Withdrawal_Limit > 0),
    PIN VARCHAR(255) NOT NULL,
    CONSTRAINT chk_card_dates CHECK (Expiry_Date > Issue_Date)
);

-- Table 3: Transactions
CREATE TABLE Transactions (
    Transaction_ID SERIAL PRIMARY KEY,
    Customer_ID INTEGER NOT NULL REFERENCES Customers(Customer_ID) ON DELETE CASCADE,
    Card_ID INTEGER NOT NULL REFERENCES ATM_Cards(Card_ID) ON DELETE CASCADE,
    Transaction_Type VARCHAR(30) NOT NULL CHECK (Transaction_Type IN ('Withdrawal', 'Deposit', 'Balance Inquiry')),
    Transaction_Amount NUMERIC(15, 2) NOT NULL DEFAULT 0.00 CHECK (Transaction_Amount >= 0),
    Transaction_Date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    Transaction_Status VARCHAR(20) NOT NULL DEFAULT 'Completed' CHECK (Transaction_Status IN ('Completed', 'Failed', 'Pending')),
    Description TEXT
);

-- Indexes for fast searching
CREATE INDEX idx_customers_cnic ON Customers(CNIC);
CREATE INDEX idx_customers_account ON Customers(Account_Number);
CREATE INDEX idx_cards_customer ON ATM_Cards(Customer_ID);
CREATE INDEX idx_transactions_customer ON Transactions(Customer_ID);
CREATE INDEX idx_transactions_date ON Transactions(Transaction_Date);

-- Sample Seed Data for Demonstration
INSERT INTO Customers (Full_Name, Father_Name, CNIC, Phone_Number, Email, Address, Date_Of_Birth, Account_Number, Account_Type, Account_Balance, Account_Status)
VALUES 
('Ahmed Raza', 'Muhammad Tariq', '35202-1234567-1', '0300-1234567', 'ahmed.raza@example.com', 'House 14, Block B, Model Town, Lahore', '1992-05-14', 'PK36BANK000100112233', 'Current', 150000.00, 'Active'),
('Fatima Noor', 'Abdul Rehman', '42101-7654321-2', '0321-9876543', 'fatima.noor@example.com', 'Flat 4B, Clifton Block 5, Karachi', '1995-11-22', 'PK36BANK000100445566', 'Savings', 275500.50, 'Active');
