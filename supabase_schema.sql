-- Run in Supabase SQL Editor
create table if not exists public.app_state (
  list_name text primary key,
  data jsonb not null default '[]'::jsonb,
  updated_at timestamptz not null default now()
);

create table if not exists public.daily_scan_snapshot (
  scan_date date not null,
  market text not null, -- 'NSE' or 'BSE' or 'US'
  payload jsonb not null default '[]'::jsonb,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  primary key (scan_date, market)
);

create table if not exists public.live_friction_log (
  id bigserial primary key,
  logged_at timestamptz not null default now(),
  category text not null, -- 'yahoo_gap', 'groww', 'digest', 'ui', 'other'
  ticker text,
  notes text not null
);

alter table public.app_state enable row level security;
alter table public.daily_scan_snapshot enable row level security;
alter table public.live_friction_log enable row level security;
