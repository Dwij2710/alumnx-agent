-- Safe to run more than once.
create extension if not exists vector;

create table if not exists users (
    id uuid primary key,
    created_at timestamptz not null default now(),
    last_seen_at timestamptz not null default now()
);

create table if not exists conversations (
    id uuid primary key,
    user_id uuid not null references users (id) on delete cascade,
    title text not null default 'New chat',
    summary text not null default '',
    summarised_to bigint not null default 0,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);
create index if not exists conversations_by_user on conversations (user_id, updated_at desc);

create table if not exists messages (
    id bigint generated always as identity primary key,
    conversation_id uuid not null references conversations (id) on delete cascade,
    role text not null check (role in ('user', 'assistant')),
    content text not null,
    sources jsonb not null default '[]',      -- Knowledge Base sections used
    jobs jsonb not null default '[]',         -- job cards shown with the reply
    attachment jsonb,                         -- file name and size only, never the file
    question_type text,
    created_at timestamptz not null default now()
);
create index if not exists messages_by_conversation on messages (conversation_id, id);

create table if not exists resume_profiles (
    user_id uuid primary key references users (id) on delete cascade,
    file_name text not null,
    profile jsonb not null,
    updated_at timestamptz not null default now()
);

create table if not exists kb_passages (
    id int primary key,
    section text not null,
    content text not null,
    embedding vector(768) not null,
    words tsvector generated always as (to_tsvector('english', section || ' ' || content)) stored
);
create index if not exists kb_passages_words on kb_passages using gin (words);

-- One row for every model call. Costs stay here even if the user deletes the chat.
create table if not exists llm_calls (
    id bigint generated always as identity primary key,
    conversation_id uuid references conversations (id) on delete set null,
    question_id bigint references messages (id) on delete set null,
    stage text not null,
    model text not null,
    input_tokens int not null default 0,
    cached_tokens int not null default 0,
    output_tokens int not null default 0,
    thinking_tokens int not null default 0,
    cost_usd numeric(14, 9) not null default 0,
    latency_ms int not null default 0,
    created_at timestamptz not null default now()
);
create index if not exists llm_calls_by_conversation on llm_calls (conversation_id);
create index if not exists llm_calls_by_time on llm_calls (created_at);

-- A reply can have one human rating and one AI rating. Both are kept.
create table if not exists feedback (
    id bigint generated always as identity primary key,
    message_id bigint not null references messages (id) on delete cascade,
    source text not null check (source in ('human', 'ai')),
    rating text not null check (rating in ('happy', 'neutral', 'not_happy')),
    created_at timestamptz not null default now(),
    unique (message_id, source)
);

create table if not exists rate_limits (
    key text not null,
    window_start timestamptz not null,
    hits int not null default 1,
    primary key (key, window_start)
);

-- Was the question answered? Shows Alumnx what is missing from the Knowledge Base.
alter table messages add column if not exists answered text check (answered in ('yes', 'partly', 'no'));
create index if not exists messages_by_time on messages (created_at);
