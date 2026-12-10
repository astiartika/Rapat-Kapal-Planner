create table if not exists public.shipping_line_recipients (code text primary key, name text not null, recipients text[] not null, cc text[] not null default '{}');
create table if not exists public.upload_history (id text primary key, filename text not null, created_at timestamptz default now());
create table if not exists public.vessel_schedules (id text primary key, upload_id text not null references public.upload_history(id), data jsonb not null, updated_at timestamptz default now());
create table if not exists public.email_logs (id text primary key, vessel_id text not null references public.vessel_schedules(id), recipients text[] not null, cc text[] not null, subject text not null, body text not null, status text not null, detail text, created_at timestamptz default now());
alter table public.shipping_line_recipients enable row level security;
alter table public.upload_history enable row level security;
alter table public.vessel_schedules enable row level security;
alter table public.email_logs enable row level security;
-- Server-side service role only; do not expose the key to browsers.
