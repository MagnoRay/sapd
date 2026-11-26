import enum
from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


# --- 1. ENUMS DEL DOMINIO ---

class UserRole(str, enum.Enum):
    ADMIN = "ADMIN"
    COMPANY_USER = "COMPANY_USER"
    PLATFORM_ADMIN = "PLATFORM_ADMIN"


class JobStatus(str, enum.Enum):
    QUEUED = "QUEUED"
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    RETIRING = "RETIRING"


class PaymentMethod(str, enum.Enum):
    YAPE = "YAPE"
    PLIN = "PLIN"
    TRANSFERENCIA = "TRANSFERENCIA"
    ADMIN_ADJUST = "ADMIN_ADJUST"


class TransactionStatus(str, enum.Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class WalletMovementType(str, enum.Enum):
    TOP_UP = "TOP_UP"
    USAGE_DEDUCTION = "USAGE_DEDUCTION"
    ADJUSTMENT = "ADJUSTMENT"


# --- 2. BASE DECLARATIVA ---

class Base(DeclarativeBase):
    pass


# --- 3. MODELOS ORM (SQLAlchemy 2.x) ---

class Company(Base):
    __tablename__ = "companies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    ruc: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    prompt_template: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    users: Mapped[list["User"]] = relationship(back_populates="company")
    tareo_jobs: Mapped[list["TareoJob"]] = relationship(back_populates="company")
    token_logs: Mapped[list["TokenLog"]] = relationship(back_populates="company")
    transactions: Mapped[list["Transaction"]] = relationship(back_populates="company")


class PricingConfig(Base):
    __tablename__ = "pricing_configs"
    __table_args__ = (
        # Solo una configuración activa por modelo en PostgreSQL
        Index(
            "uq_pricing_configs_active_model",
            "model_name",
            unique=True,
            postgresql_where=text("is_active IS TRUE"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    model_name: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    gemini_in_usd_1m: Mapped[Decimal] = mapped_column(Numeric(12, 6), nullable=False)
    gemini_out_usd_1m: Mapped[Decimal] = mapped_column(Numeric(12, 6), nullable=False)
    user_in_pen_1k: Mapped[Decimal] = mapped_column(Numeric(12, 6), nullable=False)
    user_out_pen_1k: Mapped[Decimal] = mapped_column(Numeric(12, 6), nullable=False)
    exchange_rate: Mapped[Decimal] = mapped_column(Numeric(12, 6), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    start_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_date: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    token_logs: Mapped[list["TokenLog"]] = relationship(back_populates="pricing_config")


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    company_id: Mapped[int] = mapped_column(
        ForeignKey("companies.id"), nullable=False, index=True
    )
    gmail_email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    google_sub: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    full_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    role: Mapped[UserRole] = mapped_column(
        Enum(UserRole, name="user_role"), default=UserRole.COMPANY_USER, nullable=False
    )
    balance_pen: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00"), nullable=False
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    company: Mapped["Company"] = relationship(back_populates="users")
    tareo_jobs: Mapped[list["TareoJob"]] = relationship(back_populates="user")
    token_logs: Mapped[list["TokenLog"]] = relationship(back_populates="user")
    transactions: Mapped[list["Transaction"]] = relationship(
        back_populates="user", foreign_keys="Transaction.user_id"
    )
    approved_transactions: Mapped[list["Transaction"]] = relationship(
        back_populates="approver", foreign_keys="Transaction.approved_by"
    )


class TareoJob(Base):
    __tablename__ = "tareo_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    company_id: Mapped[int] = mapped_column(
        ForeignKey("companies.id"), nullable=False, index=True
    )
    file_name: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    pages_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    status: Mapped[JobStatus] = mapped_column(
        Enum(JobStatus, name="job_status"), default=JobStatus.QUEUED, nullable=False, index=True
    )
    input_file_url: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    output_excel_url: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    total_gemini_cost_pen: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), default=Decimal("0.000000"), nullable=False
    )
    total_user_charged_pen: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), default=Decimal("0.000000"), nullable=False
    )
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    user: Mapped["User"] = relationship(back_populates="tareo_jobs")
    company: Mapped["Company"] = relationship(back_populates="tareo_jobs")
    token_logs: Mapped[list["TokenLog"]] = relationship(back_populates="tareo_job")
    wallet_logs: Mapped[list["GeminiWalletLog"]] = relationship(back_populates="tareo_job")


class TokenLog(Base):
    __tablename__ = "token_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tareo_job_id: Mapped[int] = mapped_column(
        ForeignKey("tareo_jobs.id"), nullable=False, index=True
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    company_id: Mapped[int] = mapped_column(
        ForeignKey("companies.id"), nullable=False, index=True
    )
    pricing_config_id: Mapped[int] = mapped_column(
        ForeignKey("pricing_configs.id"), nullable=False, index=True
    )
    model_name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    gemini_cost_usd: Mapped[Decimal] = mapped_column(Numeric(14, 8), nullable=False)
    gemini_cost_pen: Mapped[Decimal] = mapped_column(Numeric(14, 8), nullable=False)
    user_charged_pen: Mapped[Decimal] = mapped_column(Numeric(14, 8), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )

    tareo_job: Mapped["TareoJob"] = relationship(back_populates="token_logs")
    user: Mapped["User"] = relationship(back_populates="token_logs")
    company: Mapped["Company"] = relationship(back_populates="token_logs")
    pricing_config: Mapped["PricingConfig"] = relationship(back_populates="token_logs")


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        UniqueConstraint("operation_ref", name="uq_transactions_operation_ref"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    company_id: Mapped[int] = mapped_column(
        ForeignKey("companies.id"), nullable=False, index=True
    )
    approved_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    amount_pen: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    payment_method: Mapped[PaymentMethod] = mapped_column(
        Enum(PaymentMethod, name="payment_method"), nullable=False
    )
    operation_ref: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[TransactionStatus] = mapped_column(
        Enum(TransactionStatus, name="transaction_status"),
        default=TransactionStatus.PENDING,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )

    user: Mapped["User"] = relationship(
        back_populates="transactions", foreign_keys=[user_id]
    )
    company: Mapped["Company"] = relationship(back_populates="transactions")
    approver: Mapped[Optional["User"]] = relationship(
        back_populates="approved_transactions", foreign_keys=[approved_by]
    )


class GeminiWalletLog(Base):
    __tablename__ = "gemini_wallet_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tareo_job_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("tareo_jobs.id"), nullable=True, index=True
    )
    type: Mapped[WalletMovementType] = mapped_column(
        Enum(WalletMovementType, name="wallet_movement_type"), nullable=False
    )
    amount_usd: Mapped[Decimal] = mapped_column(Numeric(14, 8), nullable=False)
    balance_after_usd: Mapped[Decimal] = mapped_column(Numeric(14, 8), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )

    tareo_job: Mapped[Optional["TareoJob"]] = relationship(back_populates="wallet_logs")