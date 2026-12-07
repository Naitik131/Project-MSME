
from datetime import datetime, timezone

from sqlalchemy import (
    String,
    Integer,
    Float,
    ForeignKey,
    Text,
    DateTime,
    Date,
    UniqueConstraint,
)
from datetime import date
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database.connection import Base


# TABLE 1: CUSTOMERS

class Customer(Base):
    __tablename__ = "customers"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    phone: Mapped[str] = mapped_column(String(20), unique=True)
    email: Mapped[str | None] = mapped_column(
        String(100), nullable=True
    )

    orders: Mapped[list["Order"]] = relationship(
        back_populates="customer"
    )

    messages: Mapped[list["Message"]] = relationship(
        back_populates="customer"
    )


# TABLE 2: PRODUCTS

class Product(Base):
    __tablename__ = "products"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    category: Mapped[str] = mapped_column(String(50))
    stock_sqft: Mapped[float] = mapped_column(Float, default=0)
    price_per_sqft: Mapped[float] = mapped_column(Float)


# TABLE 3: ORDERS

class Order(Base):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(primary_key=True)

    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id")
    )

    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id")
    )

    quantity: Mapped[float] = mapped_column(Float)

    status: Mapped[str] = mapped_column(
        String(30), default="pending"
    )

    customer: Mapped["Customer"] = relationship(
        back_populates="orders"
    )


# TABLE 4: MESSAGES

class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(primary_key=True)

    customer_id: Mapped[int | None] = mapped_column(
        ForeignKey("customers.id"),
        nullable=True
    )
    direction: Mapped[str] = mapped_column(
    String(20),
    default="inbound"
)

    content: Mapped[str] = mapped_column(Text)

    intent: Mapped[str] = mapped_column(
        String(50), default="other"
    )

    channel: Mapped[str] = mapped_column(
        String(30), default="manual"
    )

    status: Mapped[str] = mapped_column(
        String(30), default="received"
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )

    customer: Mapped["Customer | None"] = relationship(
        back_populates="messages"
    )
    conversation_id: Mapped[int | None] = mapped_column(
        ForeignKey("conversations.id"), nullable=True
    )

    conversation: Mapped["Conversation | None"] = relationship(
        back_populates="messages"
    )

class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[int] = mapped_column(primary_key=True)

    customer_id: Mapped[int | None] = mapped_column(
        ForeignKey("customers.id"), nullable=True
    )

    channel: Mapped[str] = mapped_column(String(30), default="manual")

    status: Mapped[str] = mapped_column(String(30), default="active")

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )

    customer: Mapped["Customer | None"] = relationship()

    messages: Mapped[list["Message"]] = relationship(
        back_populates="conversation"
    )


class ConversationSummary(Base):
    __tablename__ = "conversation_summaries"

    id: Mapped[int] = mapped_column(primary_key=True)

    conversation_id: Mapped[int] = mapped_column(
        ForeignKey("conversations.id"),
        unique=True
    )

    summary: Mapped[str] = mapped_column(Text, default="")

    message_count: Mapped[int] = mapped_column(Integer, default=0)

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc)
    
    )
    last_message_id: Mapped[int | None] = mapped_column(
    Integer,
    nullable=True,
    default=None
)
    

    conversation: Mapped["Conversation"] = relationship()



class CustomerMemory(Base):
    __tablename__ = "customer_memories"

    id: Mapped[int] = mapped_column(primary_key=True)

    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id"),
        nullable=False
    )

    conversation_id: Mapped[int | None] = mapped_column(
        ForeignKey("conversations.id"),
        nullable=True
    )

    source_message_id: Mapped[int | None] = mapped_column(
        ForeignKey("messages.id"),
        nullable=True
    )

    memory_type: Mapped[str] = mapped_column(String(30))

    content: Mapped[str] = mapped_column(Text)

    confidence: Mapped[float] = mapped_column(Float, default=0.8)

    status: Mapped[str] = mapped_column(
        String(20),
        default="active"
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc)
    )
    superseded_by_id: Mapped[int | None] = mapped_column(
    ForeignKey("customer_memories.id"),
    nullable=True   
    )



# TABLE: BUSINESS EVENTS

class BusinessEvent(Base):
    __tablename__ = "business_events"

    id: Mapped[int] = mapped_column(primary_key=True)

    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id"),
        nullable=False
    )

    conversation_id: Mapped[int] = mapped_column(
        ForeignKey("conversations.id"),
        nullable=False
    )

    source_message_id: Mapped[int] = mapped_column(
        ForeignKey("messages.id"),
        nullable=False
    )

    event_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False
    )

    title: Mapped[str] = mapped_column(
        String(200),
        nullable=False
    )

    details: Mapped[str] = mapped_column(
        Text,
        default="{}"
    )

    status: Mapped[str] = mapped_column(
        String(30),
        default="open"
    )

    confidence: Mapped[float] = mapped_column(
        Float,
        default=0.8
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc)
    )

    customer: Mapped["Customer"] = relationship()

    conversation: Mapped["Conversation"] = relationship()

    source_message: Mapped["Message"] = relationship()


# TABLE: INTELLIGENCE PROCESSING STATE
# One row per (conversation, component). Tracks the last message each
# pipeline component has processed so components advance independently
# and a failure in one does not cause others to reprocess or skip.

class IntelligenceProcessingState(Base):
    __tablename__ = "intelligence_processing_state"
    __table_args__ = (
        UniqueConstraint("conversation_id", "component"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    conversation_id: Mapped[int] = mapped_column(
        ForeignKey("conversations.id"),
        nullable=False
    )

    # "summary" | "memory" | "events"
    component: Mapped[str] = mapped_column(String(30), nullable=False)

    last_message_id: Mapped[int] = mapped_column(Integer, default=0)

    # "success" | "failed" | "skipped"
    status: Mapped[str] = mapped_column(String(20), default="success")

    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    failure_count: Mapped[int] = mapped_column(Integer, default=0)

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc)
    )


# TABLE: RECOMMENDATIONS
# Deterministic, evidence-backed suggestions for the owner. Approval only
# authorises internal follow-up work (a task); nothing external happens.

class Recommendation(Base):
    __tablename__ = "recommendations"

    id: Mapped[int] = mapped_column(primary_key=True)

    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id"), nullable=False
    )
    conversation_id: Mapped[int | None] = mapped_column(
        ForeignKey("conversations.id"), nullable=True
    )
    business_event_id: Mapped[int | None] = mapped_column(
        ForeignKey("business_events.id"), nullable=True
    )
    memory_id: Mapped[int | None] = mapped_column(
        ForeignKey("customer_memories.id"), nullable=True
    )
    source_message_id: Mapped[int | None] = mapped_column(
        ForeignKey("messages.id"), nullable=True
    )

    # One recommendation per source record, ever (e.g. "event:12").
    # Prevents re-creating rejected/approved recommendations.
    dedupe_key: Mapped[str] = mapped_column(String(80), unique=True)

    # Groups recommendations about the same unresolved issue
    # (customer + type + product) to avoid parallel duplicates.
    issue_key: Mapped[str] = mapped_column(String(200), index=True)

    recommendation_type: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    evidence: Mapped[str] = mapped_column(Text, default="{}")  # JSON

    priority: Mapped[str] = mapped_column(String(10), default="medium")
    status: Mapped[str] = mapped_column(String(20), default="pending")

    decided_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    decision_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    deferred_until: Mapped[date | None] = mapped_column(Date, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc)
    )

    customer: Mapped["Customer"] = relationship()
    conversation: Mapped["Conversation | None"] = relationship()
    business_event: Mapped["BusinessEvent | None"] = relationship()
    task: Mapped["FollowUpTask | None"] = relationship(
        back_populates="recommendation"
    )


# TABLE: FOLLOW-UP TASKS

class FollowUpTask(Base):
    __tablename__ = "follow_up_tasks"

    id: Mapped[int] = mapped_column(primary_key=True)

    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")

    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id"), nullable=False
    )
    conversation_id: Mapped[int | None] = mapped_column(
        ForeignKey("conversations.id"), nullable=True
    )
    # Unique: one task per recommendation (repeat approvals are no-ops).
    recommendation_id: Mapped[int | None] = mapped_column(
        ForeignKey("recommendations.id"), nullable=True, unique=True
    )

    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    priority: Mapped[str] = mapped_column(String(10), default="medium")
    status: Mapped[str] = mapped_column(String(20), default="open")

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc)
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    customer: Mapped["Customer"] = relationship()
    conversation: Mapped["Conversation | None"] = relationship()
    recommendation: Mapped["Recommendation | None"] = relationship(
        back_populates="task"
    )


# TABLE: AUDIT LOG (owner actions)

class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_type: Mapped[str] = mapped_column(String(30), index=True)
    entity_id: Mapped[int] = mapped_column(Integer, index=True)
    action: Mapped[str] = mapped_column(String(40))
    actor: Mapped[str] = mapped_column(String(50), default="owner")
    details: Mapped[str] = mapped_column(Text, default="{}")  # JSON
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )


# INTEGRATION & ACTION FOUNDATION
# Workspace scoping applies to these tables only; existing business tables
# stay single-workspace for now (implicitly the default workspace).

DEFAULT_WORKSPACE_ID = 1


class Workspace(Base):
    __tablename__ = "workspaces"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )


class IntegrationConnection(Base):
    __tablename__ = "integration_connections"
    __table_args__ = (UniqueConstraint("workspace_id", "provider"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id"), nullable=False)
    provider: Mapped[str] = mapped_column(String(50))

    # "connected" | "disconnected" | "error"
    status: Mapped[str] = mapped_column(String(20), default="disconnected")
    # JSON list subset of ["read", "write"]
    permissions: Mapped[str] = mapped_column(Text, default="[]")
    # Non-secret settings only (JSON). Secrets live in integration_credentials.
    config: Mapped[str] = mapped_column(Text, default="{}")
    credential_ref: Mapped[str | None] = mapped_column(String(80), nullable=True)

    connected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_sync_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc)
    )


class IntegrationSyncRun(Base):
    __tablename__ = "integration_sync_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    connection_id: Mapped[int] = mapped_column(
        ForeignKey("integration_connections.id"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(20))  # "success" | "failed"
    records_synced: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class IntegrationCredential(Base):
    """Encrypted secrets. Never serialised to API responses."""
    __tablename__ = "integration_credentials"

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id"), nullable=False)
    ref: Mapped[str] = mapped_column(String(80), unique=True)
    ciphertext: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )


class ActionExecution(Base):
    __tablename__ = "action_executions"

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id"), nullable=False, index=True)

    action_name: Mapped[str] = mapped_column(String(80))
    provider: Mapped[str] = mapped_column(String(50))
    operation: Mapped[str] = mapped_column(String(80))
    permission: Mapped[str] = mapped_column(String(10))  # "read" | "write"

    # proposed | awaiting_approval | approved | executing | completed | failed | rejected
    status: Mapped[str] = mapped_column(String(20))
    requires_approval: Mapped[bool] = mapped_column(default=True)
    idempotency_key: Mapped[str] = mapped_column(String(100), unique=True)

    input: Mapped[str] = mapped_column(Text, default="{}")          # JSON
    result: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)

    # Who/what proposed it: "owner" or an agent name, plus optional source records
    initiated_by: Mapped[str] = mapped_column(String(50), default="owner")
    source_type: Mapped[str | None] = mapped_column(String(30), nullable=True)
    recommendation_id: Mapped[int | None] = mapped_column(ForeignKey("recommendations.id"), nullable=True)
    task_id: Mapped[int | None] = mapped_column(ForeignKey("follow_up_tasks.id"), nullable=True)
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id"), nullable=True)
    conversation_id: Mapped[int | None] = mapped_column(ForeignKey("conversations.id"), nullable=True)
    # Agent autonomy policy applied at proposal time (None for owner-initiated actions)
    policy_mode: Mapped[str | None] = mapped_column(String(20), nullable=True)

    decided_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc)
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


# TABLE: ACTION POLICIES (agent autonomy, per workspace; absent row = definition default)

class ActionPolicy(Base):
    __tablename__ = "action_policies"
    __table_args__ = (UniqueConstraint("workspace_id", "action_name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id"), index=True)
    action_name: Mapped[str] = mapped_column(String(80))
    # autonomous | approval_required | restricted
    mode: Mapped[str] = mapped_column(String(20))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc)
    )
