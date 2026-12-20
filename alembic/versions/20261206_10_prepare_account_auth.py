"""Prepare account credentials, identities, challenges and device sessions."""

import sqlalchemy as sa
from alembic import op

revision = "20261206_10"
down_revision = "20261122_09"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True))
    op.create_table(
        'apple_revocation_jobs',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('client_id', sa.String(length=255), nullable=False),
        sa.Column('encrypted_credential', sa.LargeBinary(), nullable=True),
        sa.Column('attempts', sa.Integer(), server_default='0', nullable=False),
        sa.Column('next_attempt_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint('attempts >= 0', name='ck_apple_revocation_jobs_attempts'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_apple_revocation_jobs_next_attempt_at'), 'apple_revocation_jobs', ['next_attempt_at'], unique=False)
    op.create_table(
        'pending_registrations',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('email', sa.String(length=254), nullable=False),
        sa.Column('password_hash', sa.String(length=255), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('status', sa.String(length=16), server_default='pending', nullable=False),
        sa.CheckConstraint("status IN ('pending', 'completed', 'cancelled')", name='ck_pending_registrations_status'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_pending_registrations_email'), 'pending_registrations', ['email'], unique=False)
    op.create_index(op.f('ix_pending_registrations_expires_at'), 'pending_registrations', ['expires_at'], unique=False)
    op.create_table(
        'device_sessions',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('last_refreshed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('id', 'user_id', name='uq_device_sessions_id_user')
    )
    op.create_index(op.f('ix_device_sessions_user_id'), 'device_sessions', ['user_id'], unique=False)
    op.create_table(
        'external_identities',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('provider', sa.String(length=16), nullable=False),
        sa.Column('issuer', sa.String(length=255), nullable=False),
        sa.Column('subject', sa.String(length=255), nullable=False),
        sa.Column('linked_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('last_used_at', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("provider IN ('google', 'apple')", name='ck_external_identities_provider'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('provider', 'issuer', 'subject', name='uq_external_identities_identity'),
        sa.UniqueConstraint('user_id', 'provider', name='uq_external_identities_user_provider')
    )
    op.create_table(
        'password_credentials',
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('password_hash', sa.String(length=255), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('user_id')
    )
    op.create_table(
        'access_tokens',
        sa.Column('token_digest', sa.String(length=64), nullable=False),
        sa.Column('session_id', sa.Uuid(), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['session_id'], ['device_sessions.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('token_digest')
    )
    op.create_index(op.f('ix_access_tokens_expires_at'), 'access_tokens', ['expires_at'], unique=False)
    op.create_index(op.f('ix_access_tokens_session_id'), 'access_tokens', ['session_id'], unique=False)
    op.create_table(
        'account_challenges',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('purpose', sa.String(length=32), nullable=False),
        sa.Column('secret_digest', sa.String(length=64), nullable=False),
        sa.Column('nonce_digest', sa.String(length=64), nullable=True),
        sa.Column('user_id', sa.Uuid(), nullable=True),
        sa.Column('registration_id', sa.Uuid(), nullable=True),
        sa.Column('session_id', sa.Uuid(), nullable=True),
        sa.Column('provider', sa.String(length=16), nullable=True),
        sa.Column('operation', sa.String(length=64), nullable=True),
        sa.Column('target_email', sa.String(length=254), nullable=True),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('used_at', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("(operation IS NOT NULL) = (purpose IN ('reauth', 'provider_reauth'))", name='ck_account_challenges_operation'),
        sa.CheckConstraint("(purpose = 'verify_email' AND (user_id IS NULL) <> (registration_id IS NULL)) OR (purpose IN ('reset_password', 'change_email', 'reauth', 'provider_login', 'provider_link', 'provider_reauth') AND registration_id IS NULL AND (user_id IS NULL) = (purpose = 'provider_login'))", name='ck_account_challenges_owner'),
        sa.CheckConstraint("(purpose IN ('provider_login', 'provider_link', 'provider_reauth') AND provider IS NOT NULL AND provider IN ('google', 'apple') AND nonce_digest IS NOT NULL) OR (purpose NOT IN ('provider_login', 'provider_link', 'provider_reauth') AND provider IS NULL AND nonce_digest IS NULL)", name='ck_account_challenges_provider'),
        sa.CheckConstraint("(session_id IS NOT NULL) = (purpose IN ('change_email', 'reauth', 'provider_link', 'provider_reauth'))", name='ck_account_challenges_session'),
        sa.CheckConstraint("(target_email IS NOT NULL) = (purpose = 'change_email')", name='ck_account_challenges_email'),
        sa.ForeignKeyConstraint(['registration_id'], ['pending_registrations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['session_id', 'user_id'], ['device_sessions.id', 'device_sessions.user_id'], name='fk_account_challenges_session_owner', ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('secret_digest')
    )
    op.create_index(op.f('ix_account_challenges_expires_at'), 'account_challenges', ['expires_at'], unique=False)
    op.create_index(op.f('ix_account_challenges_registration_id'), 'account_challenges', ['registration_id'], unique=False)
    op.create_index(op.f('ix_account_challenges_session_id'), 'account_challenges', ['session_id'], unique=False)
    op.create_index(op.f('ix_account_challenges_user_id'), 'account_challenges', ['user_id'], unique=False)
    op.create_table(
        'refresh_tokens',
        sa.Column('token_digest', sa.String(length=64), nullable=False),
        sa.Column('session_id', sa.Uuid(), nullable=False),
        sa.Column('generation', sa.Integer(), nullable=False),
        sa.Column('issued_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('used_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('successor_generation', sa.Integer(), nullable=True),
        sa.Column('attempt_digest', sa.String(length=64), nullable=True),
        sa.Column('recovery_until', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint('(attempt_digest IS NULL AND recovery_until IS NULL) OR (attempt_digest IS NOT NULL AND recovery_until IS NOT NULL AND successor_generation IS NOT NULL)', name='ck_refresh_tokens_recovery'),
        sa.CheckConstraint('generation >= 0', name='ck_refresh_tokens_generation'),
        sa.CheckConstraint('successor_generation IS NULL OR (used_at IS NOT NULL AND successor_generation = generation + 1)', name='ck_refresh_tokens_successor'),
        sa.ForeignKeyConstraint(['session_id', 'successor_generation'], ['refresh_tokens.session_id', 'refresh_tokens.generation'], name='fk_refresh_tokens_successor'),
        sa.ForeignKeyConstraint(['session_id'], ['device_sessions.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('token_digest'),
        sa.UniqueConstraint('session_id', 'generation', name='uq_refresh_tokens_session_generation')
    )
    op.create_index('uq_refresh_tokens_current_session', 'refresh_tokens', ['session_id'], unique=True, postgresql_where=sa.text('used_at IS NULL'), sqlite_where=sa.text('used_at IS NULL'))
    op.execute("INSERT INTO password_credentials (user_id, password_hash) SELECT id, password_hash FROM users")
    with op.batch_alter_table("users") as batch:
        batch.drop_column("password_hash")


def downgrade() -> None:
    raise RuntimeError("Downgrading would discard account authentication data.")
