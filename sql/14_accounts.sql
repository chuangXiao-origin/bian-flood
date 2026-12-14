-- 仅保存本机创建的普通用户。两个内置账号由服务启动配置提供。
CREATE TABLE flood.app_user (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    username varchar(32) NOT NULL,
    username_key varchar(32) NOT NULL UNIQUE,
    password_hash text NOT NULL,
    enabled boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    revision integer NOT NULL DEFAULT 1
);
