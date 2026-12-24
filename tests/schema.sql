BEGIN;
INSERT INTO users (client_id, external_id) VALUES ('telegram','42'), ('other','42');
INSERT INTO user_retention (user_id) VALUES (1);
INSERT INTO calendar_subscriptions (user_id, external_id) VALUES (1, gen_random_uuid());
INSERT INTO caldera_cleanups (external_id) SELECT external_id FROM calendar_subscriptions;
DO $$
BEGIN
    IF (SELECT count(*) FROM pg_tables WHERE schemaname='public' AND tablename <> 'alembic_version') <> 16 THEN
        RAISE EXCEPTION 'Unexpected table count';
    END IF;
    BEGIN
        UPDATE user_retention SET request_id=gen_random_uuid(), requested_at=now(),
            delivered_at=now(), expires_at=now()+interval '47 hours';
        RAISE EXCEPTION 'Invalid expiry accepted';
    EXCEPTION WHEN check_violation THEN NULL;
    END;
    UPDATE user_retention SET request_id=gen_random_uuid(), requested_at=now(),
        delivered_at=now(), expires_at=now()+interval '48 hours';
    DELETE FROM users WHERE id=1;
    IF EXISTS (SELECT FROM user_retention) OR EXISTS (SELECT FROM calendar_subscriptions)
       OR NOT EXISTS (SELECT FROM caldera_cleanups) THEN
        RAISE EXCEPTION 'Incorrect cascade';
    END IF;
END $$;
ROLLBACK;
