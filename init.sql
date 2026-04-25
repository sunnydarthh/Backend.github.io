-- ─────────────────────────────────────────────
-- EduTask — PostgreSQL Initial Schema
-- Dijalankan otomatis oleh Docker saat pertama kali
-- ─────────────────────────────────────────────

-- Enum types
CREATE TYPE task_status   AS ENUM ('pending', 'completed');
CREATE TYPE task_priority AS ENUM ('low', 'medium', 'high');
CREATE TYPE mat_category  AS ENUM ('notes', 'summary', 'reference', 'exercise');

-- Tasks table
CREATE TABLE IF NOT EXISTS tasks (
    id          SERIAL          PRIMARY KEY,
    title       VARCHAR(255)    NOT NULL,
    description TEXT            DEFAULT '',
    subject     VARCHAR(100)    DEFAULT '',
    deadline    TIMESTAMPTZ,
    status      task_status     NOT NULL DEFAULT 'pending',
    priority    task_priority   NOT NULL DEFAULT 'medium',
    created_at  TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    updated_at  TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);

-- Materials table
CREATE TABLE IF NOT EXISTS materials (
    id          SERIAL          PRIMARY KEY,
    title       VARCHAR(255)    NOT NULL,
    content     TEXT            DEFAULT '',
    subject     VARCHAR(100)    DEFAULT '',
    category    mat_category    NOT NULL DEFAULT 'notes',
    tags        VARCHAR(255)    DEFAULT '',
    created_at  TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    updated_at  TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);

-- Auto-update updated_at via trigger
CREATE OR REPLACE FUNCTION update_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER tasks_updated_at
    BEFORE UPDATE ON tasks
    FOR EACH ROW EXECUTE FUNCTION update_updated_at();

CREATE TRIGGER materials_updated_at
    BEFORE UPDATE ON materials
    FOR EACH ROW EXECUTE FUNCTION update_updated_at();

-- Indexes untuk query yang sering dipakai
CREATE INDEX idx_tasks_status    ON tasks(status);
CREATE INDEX idx_tasks_deadline  ON tasks(deadline ASC NULLS LAST);
CREATE INDEX idx_tasks_priority  ON tasks(priority);
CREATE INDEX idx_tasks_subject   ON tasks(subject);
CREATE INDEX idx_materials_cat   ON materials(category);
CREATE INDEX idx_materials_subj  ON materials(subject);

-- Full-text search index (PostgreSQL native)
CREATE INDEX idx_tasks_fts ON tasks
    USING GIN(to_tsvector('indonesian', coalesce(title,'') || ' ' || coalesce(description,'') || ' ' || coalesce(subject,'')));

CREATE INDEX idx_materials_fts ON materials
    USING GIN(to_tsvector('indonesian', coalesce(title,'') || ' ' || coalesce(content,'') || ' ' || coalesce(subject,'') || ' ' || coalesce(tags,'')));

-- Sample data
INSERT INTO tasks (title, description, subject, deadline, status, priority) VALUES
    ('UAS Matematika Diskrit',       'Bab 7-10: logika, himpunan, relasi',           'Matematika',      NOW() + INTERVAL '1 day',   'pending',   'high'),
    ('Laporan Praktikum Kimia Bab 3','Titrasi asam basa, lengkapi grafik',            'Kimia',           NOW() + INTERVAL '3 days',  'pending',   'medium'),
    ('Essay Sejarah Kemerdekaan RI', 'Minimal 1500 kata, sumber primer',             'Sejarah',         NOW() + INTERVAL '6 days',  'pending',   'medium'),
    ('Latihan Soal Fisika Bab 5',    'Dinamika gerak, gaya gesek',                   'Fisika',          NOW() - INTERVAL '2 days',  'completed', 'low'),
    ('Presentasi Proyek B. Inggris', 'Group presentation, 10 menit per grup',        'Bahasa Inggris',  NOW() + INTERVAL '10 days', 'pending',   'low'),
    ('Quiz Algoritma Pemrograman',   'Sorting & searching algorithms',               'Informatika',     NOW() - INTERVAL '5 days',  'completed', 'medium');

INSERT INTO materials (title, content, subject, category, tags) VALUES
    ('Hukum Newton I, II & III',          'Hukum kelembaman, F=ma, aksi-reaksi. Penerapan dalam soal dinamika...', 'Fisika',      'summary',   'ujian,bab4,penting'),
    ('Tabel Periodik & Konfigurasi Elektron','Golongan, periode, bilangan kuantum, aturan Hund dan Aufbau...',    'Kimia',       'notes',     'atom,kimia,dasar'),
    ('50 Soal Logika Matematika Diskrit', 'Proposisi, tabel kebenaran, inferensi logika. Dilengkapi jawaban...',  'Matematika',  'exercise',  'soal,uas,latihan'),
    ('Revolusi Industri & Dampaknya',     'Perkembangan mesin uap, kapitalisme, perubahan sosial abad 18-19...',  'Sejarah',     'reference', 'essay,sejarah');
