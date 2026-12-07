
from sqlalchemy import inspect, text

from database.connection import engine, Base
from database.models import (
    Customer,
    Product,
    Order,
    Message,
    Conversation,
    ConversationSummary,
    CustomerMemory,
    BusinessEvent,
    IntelligenceProcessingState,
    Recommendation,
    FollowUpTask,
    AuditLog,
    Workspace,
    IntegrationConnection,
    IntegrationSyncRun,
    IntegrationCredential,
    ActionExecution,
    DEFAULT_WORKSPACE_ID,
)


# 1. Create all missing tables
Base.metadata.create_all(bind=engine)

print("Checked and created missing tables.")

# 2. Migration: messages table
columns = {
    column["name"]
    for column in inspect(engine).get_columns("messages")
}

if "conversation_id" not in columns:
    with engine.begin() as connection:
        connection.execute(
            text("""
                ALTER TABLE messages
                ADD COLUMN conversation_id INTEGER
                REFERENCES conversations(id)
            """)
        )
    print("Added conversation_id to messages.")
else:
    print("conversation_id already exists.")

if "direction" not in columns:
    with engine.begin() as connection:
        connection.execute(
            text("""
                ALTER TABLE messages
                ADD COLUMN direction VARCHAR(20) DEFAULT 'inbound'
            """)
        )
    print("Added direction to messages.")
else:
    print("direction already exists.")


# 3. Migration: conversation_summaries table
columns = {
    column["name"]
    for column in inspect(engine).get_columns("conversation_summaries")
}

if "last_message_id" not in columns:
    with engine.begin() as connection:
        connection.execute(
            text("""
                ALTER TABLE conversation_summaries
                ADD COLUMN last_message_id INTEGER
            """)
        )
    print("Added last_message_id.")
else:
    print("last_message_id already exists.")


# 4. Migration: customer_memories table
columns = {
    column["name"]
    for column in inspect(engine).get_columns("customer_memories")
}

if "superseded_by_id" not in columns:
    with engine.begin() as connection:
        connection.execute(
            text("""
                ALTER TABLE customer_memories
                ADD COLUMN superseded_by_id INTEGER
                REFERENCES customer_memories(id)
            """)
        )
    print("Added superseded_by_id.")
else:
    print("superseded_by_id already exists.")


# 5. Verify business_events table
tables = inspect(engine).get_table_names()

for table in (
    "business_events",
    "intelligence_processing_state",
    "recommendations",
    "follow_up_tasks",
    "audit_logs",
    "workspaces",
    "integration_connections",
    "integration_sync_runs",
    "integration_credentials",
    "action_executions",
    "action_policies",
):
    if table in tables:
        print(f"{table} table exists.")
    else:
        print(f"WARNING: {table} table was not created.")

# 6. Additive columns on action_executions (agent workflow links)
columns = {c["name"] for c in inspect(engine).get_columns("action_executions")}
for name, ddl in (
    ("customer_id", "INTEGER REFERENCES customers(id)"),
    ("conversation_id", "INTEGER REFERENCES conversations(id)"),
    ("policy_mode", "VARCHAR(20)"),
):
    if name not in columns:
        with engine.begin() as connection:
            connection.execute(text(f"ALTER TABLE action_executions ADD COLUMN {name} {ddl}"))
        print(f"Added {name} to action_executions.")

# 7. Default workspace (insert only if missing; never overwrites)
with engine.begin() as connection:
    exists = connection.execute(
        text("SELECT 1 FROM workspaces WHERE id = :id"), {"id": DEFAULT_WORKSPACE_ID}
    ).first()
    if exists is None:
        connection.execute(
            text("INSERT INTO workspaces (id, name, created_at) VALUES (:id, :name, CURRENT_TIMESTAMP)"),
            {"id": DEFAULT_WORKSPACE_ID, "name": "Default workspace"},
        )
        print("Created default workspace.")
    else:
        print("Default workspace exists.")

print("\nDatabase migration completed!")
