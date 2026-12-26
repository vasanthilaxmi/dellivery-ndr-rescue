-- One encrypted invitation per chat, independent of application restarts.
CREATE TABLE IF NOT EXISTS customer_invitations (
    conversation_id uuid PRIMARY KEY REFERENCES conversations(id) ON DELETE CASCADE,
    encrypted_ticket bytea NOT NULL
);
