-- zhishu-memory 初始化：整库结构 + 公开预设种子（单文件自足）

-- 由 tools/build_init_sql.py 生成于 2026-12-02 08:23 UTC

-- 用法: psql -d mem -f install/init.sql

-- 说明: 逐句自提交执行（不包大事务）——历史迁移在新库上会留下对已删除对象的 no-op 报错，

--       逐句执行不受牵连；校验口径=末尾预设种子数与 mem 表清单。预设种子先清后灌，可反复执行。

create schema if not exists mem;

create extension if not exists pg_trgm;

-- ── migrations/2026-11-29-baseline-all.sql（整库权威结构基线）──
-- 2026-11-29 基线迁移：整库权威结构（含历史上 ad-hoc 建的 mem.doc/mem.conv/cms/growth 等全部表）。
-- 由 tools/make_baseline.py 从在线库 pg_dump --schema-only 导出并加 IF NOT EXISTS / OR REPLACE 护栏：
-- 在已有库上执行是 no-op，在新库上补齐全部结构。在线库结构变化后重跑脚本刷新本文件。
create schema if not exists mem;
create schema if not exists growth;
create schema if not exists ai;
create schema if not exists guoxue;
create schema if not exists app;
create schema if not exists cms;
--
-- PostgreSQL database dump
--


-- Dumped from database version 16.16
-- Dumped by pg_dump version 16.16

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Name: app; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA IF NOT EXISTS app;


--
-- Name: cms; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA IF NOT EXISTS cms;


--
-- Name: guoxue; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA IF NOT EXISTS guoxue;


--
-- Name: mem; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA IF NOT EXISTS mem;


--
-- Name: pg_trgm; Type: EXTENSION; Schema: -; Owner: -
--

CREATE EXTENSION IF NOT EXISTS pg_trgm WITH SCHEMA public;


--
-- Name: EXTENSION pg_trgm; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON EXTENSION pg_trgm IS 'text similarity measurement and index searching based on trigrams';


SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: user_favorite; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE IF NOT EXISTS app.user_favorite (
    id bigint NOT NULL,
    user_id text NOT NULL,
    target_type text NOT NULL,
    target_code text NOT NULL,
    kind text NOT NULL,
    selected_text text,
    start_offset integer,
    end_offset integer,
    text_hash text,
    target_text_hash text,
    color text,
    note text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    deleted_at timestamp with time zone,
    CONSTRAINT user_favorite_kind_check CHECK ((kind = ANY (ARRAY['bookmark'::text, 'underline'::text, 'highlight'::text]))),
    CONSTRAINT user_favorite_range_check CHECK ((((kind = 'bookmark'::text) AND (selected_text IS NULL) AND (start_offset IS NULL) AND (end_offset IS NULL) AND (text_hash IS NULL) AND (target_text_hash IS NULL)) OR ((kind = ANY (ARRAY['underline'::text, 'highlight'::text])) AND (selected_text IS NOT NULL) AND (length(selected_text) > 0) AND (start_offset IS NOT NULL) AND (end_offset IS NOT NULL) AND (start_offset >= 0) AND (end_offset > start_offset) AND (text_hash IS NOT NULL) AND (length(text_hash) > 0) AND (target_text_hash IS NOT NULL) AND (length(target_text_hash) > 0))))
);


--
-- Name: user_favorite_id_seq; Type: SEQUENCE; Schema: app; Owner: -
--

CREATE SEQUENCE IF NOT EXISTS app.user_favorite_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: user_favorite_id_seq; Type: SEQUENCE OWNED BY; Schema: app; Owner: -
--

ALTER SEQUENCE app.user_favorite_id_seq OWNED BY app.user_favorite.id;


--
-- Name: cms_album; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_album (
    id text NOT NULL,
    title text,
    description text,
    cover_image text,
    class_id text,
    class_name text,
    view_count text,
    image_count text,
    sort_order text,
    status text,
    is_password text,
    password text,
    create_by text,
    create_time text,
    update_by text,
    update_time text
);


--
-- Name: cms_album_image; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_album_image (
    id text NOT NULL,
    album_id text,
    image_id text,
    sort_order text,
    create_time text
);


--
-- Name: cms_book; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_book (
    id text NOT NULL,
    title text,
    sentence_summary text,
    description text,
    core_ideas text,
    golden_sentences text,
    eye_catching_opening text,
    target_audience text,
    book_influence text,
    post_reading_reflection text,
    actionable_steps text,
    reading_suggestion text,
    content text,
    create_time text,
    update_time text,
    class_id text,
    class_name text,
    view_count text,
    down_link text,
    cover_file_id text,
    people_id text,
    people_name text
);


--
-- Name: cms_book_chapters; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_book_chapters (
    id text NOT NULL,
    superior_id text,
    book_id text,
    user_id text,
    title text,
    description text,
    content text,
    content_ref_id text,
    created_at text,
    updated_at text,
    is_vip_read text,
    is_password_read text,
    is_self text,
    is_publis_read text,
    is_login_read text,
    pid text,
    sort text,
    has_child text,
    superior_title text,
    view_count text,
    class_id text,
    class_name text,
    tag_id text,
    editor_type text,
    cover_file_id text
);


--
-- Name: cms_book_list; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_book_list (
    id text NOT NULL,
    title text,
    description text,
    cover_image text,
    class_id text,
    creator_id text,
    category_id text,
    difficulty text,
    is_featured text,
    is_public text,
    allow_comments text,
    allow_share text,
    total_book_count text,
    view_count text,
    like_count text,
    favorite_count text,
    share_count text,
    comment_count text,
    average_rating text,
    rating_count text,
    last_read_at text,
    create_time text,
    update_time text,
    del_flag text,
    content text
);


--
-- Name: cms_book_list_item; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_book_list_item (
    id text NOT NULL,
    list_id text,
    sort text,
    book_id text
);


--
-- Name: cms_brand; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_brand (
    id text NOT NULL,
    name text,
    name_en text,
    slug text,
    parent_id text,
    logo text,
    site_url text,
    country text,
    founded_year text,
    description text,
    sort_order text,
    status text,
    create_time text,
    update_time text
);


--
-- Name: cms_class; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_class (
    id text NOT NULL,
    title text,
    type text,
    pid text,
    content text
);


--
-- Name: cms_class_item; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_class_item (
    id text NOT NULL,
    class_id text,
    type text,
    link_id text
);


--
-- Name: cms_code; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_code (
    id text NOT NULL,
    title text,
    description text,
    language text,
    code_content text,
    class_id text,
    class_name text,
    view_count text,
    status text,
    create_by text,
    create_time text,
    update_by text,
    update_time text
);


--
-- Name: cms_comment; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_comment (
    id text NOT NULL,
    parent_id text,
    user_id text,
    type text,
    content text,
    ref_id text,
    create_time text,
    update_time text,
    likes text
);


--
-- Name: cms_content; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_content (
    id text NOT NULL,
    ref_type text,
    ref_id text,
    source_field text,
    doc_id text,
    kb_ids text,
    block_type text,
    sort_order text,
    content text,
    props_json text,
    meta_data text,
    created_at text,
    updated_at text,
    version text,
    is_deleted text,
    deleted_at text,
    created_by text,
    updated_by text,
    url text,
    target text,
    width text,
    height text,
    alt_text text,
    poster text,
    language text,
    caption text,
    list_start_number text,
    plain_text text,
    content_hash text,
    vector_status text,
    vector_sync_time text,
    vector_error_msg text,
    entity_ref_type text,
    entity_ref_id text
);


--
-- Name: cms_content_widget; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_content_widget (
    id text NOT NULL,
    name text,
    description text,
    category text,
    props_schema text,
    example_props text,
    host_ref_types text,
    thumbnail_url text,
    status text,
    version text,
    sort_order text,
    created_at text,
    updated_at text,
    deleted_at text,
    is_deleted text
);


--
-- Name: cms_course; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_course (
    id text NOT NULL,
    title text,
    description text,
    create_time text,
    update_time text,
    content text,
    class_id text,
    class_name text,
    view_count text,
    sort text
);


--
-- Name: cms_folder; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_folder (
    id text NOT NULL,
    parent_id text,
    title text,
    description text,
    type text,
    url text,
    icon text,
    sort_order text,
    status text,
    is_public text,
    view_count text,
    tags text,
    author text,
    isbn text,
    video_url text,
    duration text,
    image_url text,
    alt_text text,
    file_url text,
    file_format text,
    file_size text,
    show_type text,
    show_type_role text,
    show_type_pass text,
    create_by text,
    create_time text,
    update_by text,
    update_time text,
    del_flag text
);


--
-- Name: cms_image; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_image (
    id text NOT NULL,
    title text,
    description text,
    create_time text,
    update_time text,
    content text,
    class_id text,
    class_name text,
    view_count text,
    img_link text,
    file_id text,
    is_password text,
    password text
);


--
-- Name: cms_knowledge; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_knowledge (
    id text NOT NULL,
    create_time text,
    update_time text,
    title text,
    content text,
    class_id text,
    class_title text,
    module_id text,
    module_name text,
    group_id text,
    group_name text,
    subject_id text,
    status text,
    source_type text,
    source_ref text,
    blocks_json text
);


--
-- Name: cms_knowledge_class; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_knowledge_class (
    id text NOT NULL,
    create_by text,
    create_time text,
    update_by text,
    update_time text,
    sys_org_code text,
    title text,
    pid text,
    has_child text
);


--
-- Name: cms_lesson; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_lesson (
    id text NOT NULL,
    subject_id text,
    stage_id text,
    class_id text,
    unit_no text,
    sort_no text,
    title text,
    subtitle text,
    icon text,
    difficulty text,
    steps_json text,
    question_ids text,
    ref_url text,
    total_steps text,
    pass_score text,
    pass_rule text,
    pass_count text,
    est_minutes text,
    cover_image text,
    status text,
    create_time text,
    update_time text
);


--
-- Name: cms_link; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_link (
    id text NOT NULL,
    create_by text,
    create_time text,
    update_by text,
    update_time text,
    keywords text,
    tag_name text,
    class_id text,
    link text,
    description text,
    sort text,
    tag_id text,
    logo text,
    detail text,
    class_name text,
    status text,
    title text,
    type text,
    password text,
    company text,
    resource_id text,
    is_fq text,
    is_magic text,
    link_type text,
    site_id text
);


--
-- Name: cms_nav; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_nav (
    id text NOT NULL,
    class_id text,
    title text,
    description text,
    create_time text,
    update_time text,
    type text,
    link_id text,
    view_count text,
    sort text,
    url text,
    icon text
);


--
-- Name: cms_nav_class; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_nav_class (
    id text NOT NULL,
    title text,
    icon text,
    model_id text,
    parent_id text,
    create_time text,
    update_time text,
    content text,
    view_count text,
    sort text
);


--
-- Name: cms_nav_model; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_nav_model (
    id text NOT NULL,
    title text,
    create_time text,
    update_time text,
    content text,
    class_id text,
    class_name text,
    view_count text,
    sort text
);


--
-- Name: cms_people; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_people (
    id text NOT NULL,
    title text,
    content text,
    create_time text,
    update_time text,
    type text
);


--
-- Name: cms_position; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_position (
    id text NOT NULL,
    class_id text,
    code text,
    title text,
    short_desc text,
    description text,
    icon text,
    level text,
    skill_tags text,
    sort_no text,
    status text,
    create_time text,
    update_time text
);


--
-- Name: cms_question; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_question (
    id text NOT NULL,
    create_time text,
    update_time text,
    title text,
    content text,
    view_count text,
    sort_no text,
    cover_image text,
    tags text,
    difficulty_level text,
    question_type text,
    frequency text,
    text_answer text,
    solution_logic text,
    key_points text,
    purpose text,
    core_principles text,
    reference_answer text,
    answer_payload text,
    related_questions text,
    status text,
    example_code text,
    class_id text,
    category text,
    ref_type text,
    ref_id text,
    term_id text,
    people_id text,
    people_name text
);


--
-- Name: cms_question_bank; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_question_bank (
    id text NOT NULL,
    name text,
    description text,
    cover_image text,
    difficulty_level text,
    subject text,
    total_questions text,
    status text,
    sort_order text,
    create_by text,
    create_time text,
    update_by text,
    update_time text,
    del_flag text
);


--
-- Name: cms_question_bank_item; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_question_bank_item (
    id text NOT NULL,
    bank_id text,
    question_id text,
    sort_order text,
    create_time text,
    update_time text
);


--
-- Name: cms_question_category; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_question_category (
    id text NOT NULL,
    name text,
    parent_id text,
    path text,
    level text,
    sort_order text,
    is_leaf text,
    status text
);


--
-- Name: cms_question_category_link; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_question_category_link (
    question_id text NOT NULL,
    category_id text NOT NULL
);


--
-- Name: cms_question_option; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_question_option (
    id text NOT NULL,
    question_id text,
    option_label text,
    option_content text,
    is_correct text,
    sort_order text,
    explanation text
);


--
-- Name: cms_readbook; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_readbook (
    id text NOT NULL,
    create_by text,
    create_time text,
    update_by text,
    update_time text,
    sys_org_code text,
    book_name text,
    content text,
    author text,
    type text
);


--
-- Name: cms_relations; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_relations (
    id text NOT NULL,
    source_id text,
    source_type text,
    target_id text,
    target_type text,
    relation_type text,
    sort text,
    extra text,
    create_by text,
    create_time text,
    update_time text
);


--
-- Name: cms_resource; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_resource (
    id text NOT NULL,
    article_id text,
    copy_type text,
    title text,
    description text,
    class_id text,
    tags text,
    content text,
    content_ref_id text,
    show_type text,
    is_password text,
    is_point_down text,
    point text,
    show_type_role text,
    show_type_pass text,
    create_time text,
    update_time text,
    "isPass" text,
    hit text,
    down_content text,
    article_title text,
    view_count text,
    down_count text,
    is_login_view text,
    view_user_level text,
    rec_level text,
    type text,
    book_id text,
    cover_file_id text
);


--
-- Name: cms_resource_class; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_resource_class (
    id text NOT NULL,
    create_by text,
    create_time text,
    update_by text,
    update_time text,
    sys_org_code text,
    title text
);


--
-- Name: cms_sentence; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_sentence (
    id text NOT NULL,
    title text,
    create_time text,
    update_time text,
    content text,
    level text,
    explanation text,
    sort text,
    people_id text,
    people_name text,
    class_name text,
    book_id text,
    book_title text,
    "group" text
);


--
-- Name: cms_site; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_site (
    id text NOT NULL,
    title text,
    description text,
    create_time text,
    update_time text,
    content text,
    class_id text,
    class_name text,
    view_count text,
    sort text,
    cover_file_id text
);


--
-- Name: cms_soft; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_soft (
    id text NOT NULL,
    create_by text,
    create_time text,
    update_by text,
    update_time text,
    sys_org_code text,
    title text,
    class_id text,
    class_name text,
    content text,
    platform text,
    class_type text,
    view_count text,
    is_open text,
    description text,
    cover_file_id text
);


--
-- Name: cms_speech; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_speech (
    id text NOT NULL,
    title text,
    description text,
    summary text,
    content text,
    people_id text,
    people_name text,
    class_id text,
    class_name text,
    view_count text,
    create_time text,
    update_time text,
    speech_time text
);


--
-- Name: cms_tag_link; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_tag_link (
    id text NOT NULL,
    type text,
    link_id text,
    tag_id text
);


--
-- Name: cms_tags; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_tags (
    id text NOT NULL,
    title text,
    class_name text
);


--
-- Name: cms_test; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_test (
    id text NOT NULL,
    test_code text,
    test_name text,
    test_type text,
    test_category text,
    description text,
    total_questions text,
    total_score text,
    pass_score text,
    time_limit text,
    difficulty text,
    tags text,
    status text,
    is_dynamic text,
    dynamic_config text,
    cover_image text,
    create_by text,
    create_time text,
    update_time text
);


--
-- Name: cms_test_option; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_test_option (
    id text NOT NULL,
    test_question_id text,
    question_id text,
    option_label text,
    option_content text,
    is_correct text,
    sort_order text,
    explanation text
);


--
-- Name: cms_test_question; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.cms_test_question (
    id text NOT NULL,
    test_id text,
    question_id text,
    question_order text,
    score text,
    is_required text,
    create_time text,
    title text,
    question_type text,
    difficulty_level text,
    text_answer text,
    blanks text,
    reference_answer text,
    answer_payload text,
    content text
);


--
-- Name: compare_album; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.compare_album (
    id text NOT NULL,
    category_id text,
    name text,
    subtitle text,
    intro text,
    content text,
    cover text,
    album_type text,
    status text,
    sort text,
    view_count text,
    create_time text,
    update_time text
);


--
-- Name: compare_category; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.compare_category (
    id text NOT NULL,
    name text,
    description text,
    icon text,
    report text,
    sort_order text,
    status text,
    create_time text,
    update_time text
);


--
-- Name: compare_product; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.compare_product (
    id text NOT NULL,
    category_id text,
    name text,
    brand text,
    brand_id text,
    model text,
    price text,
    currency text,
    image text,
    description text,
    rating text,
    is_recommended text,
    recommend_order text,
    release_date text,
    status text,
    view_count text,
    create_time text,
    update_time text
);


--
-- Name: compare_spec; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.compare_spec (
    id text NOT NULL,
    category_id text,
    name text,
    description text,
    unit text,
    data_type text,
    dict_code text,
    sort_order text,
    is_highlight text,
    is_ranking text,
    rank_direction text,
    rank_source text,
    key_name text,
    status text,
    create_time text,
    update_time text,
    group_id text
);


--
-- Name: compare_spec_group; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.compare_spec_group (
    id text NOT NULL,
    category_id text,
    name text,
    description text,
    sort_order text,
    status text,
    create_time text,
    update_time text
);


--
-- Name: compare_spec_value; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.compare_spec_value (
    id text NOT NULL,
    product_id text,
    spec_id text,
    value text,
    value_num text,
    create_time text,
    update_time text
);


--
-- Name: compare_table; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.compare_table (
    id text NOT NULL,
    title text,
    subtitle text,
    category_id text,
    bind_type text,
    bind_id text,
    create_by text,
    member_hash text,
    cover text,
    intro text,
    remark text,
    status text,
    sort text,
    view_count text,
    create_time text,
    update_time text
);


--
-- Name: compare_table_cell; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.compare_table_cell (
    id text NOT NULL,
    row_id text,
    col_id text,
    value text,
    value_num text,
    create_time text,
    update_time text
);


--
-- Name: compare_table_col; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.compare_table_col (
    id text NOT NULL,
    table_id text,
    key_name text,
    title text,
    note text,
    data_type text,
    unit text,
    is_ranking text,
    rank_direction text,
    align text,
    width text,
    sort text,
    create_time text,
    update_time text
);


--
-- Name: compare_table_row; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.compare_table_row (
    id text NOT NULL,
    table_id text,
    label text,
    subtitle text,
    entity_type text,
    entity_id text,
    cover text,
    note text,
    sort text,
    create_time text,
    update_time text
);


--
-- Name: sys_file; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.sys_file (
    id text NOT NULL,
    file_name text,
    url text,
    oss_id text,
    create_by text,
    create_time text,
    update_by text,
    update_time text
);


--
-- Name: tcm_doctors; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.tcm_doctors (
    id text NOT NULL,
    name text,
    region text,
    institution_id text,
    institution_name text,
    province text,
    city text,
    district text,
    specialty text,
    description text,
    avatar text,
    tags text,
    created_at text,
    updated_at text,
    content text,
    people_id text
);


--
-- Name: tcm_sh_articles; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.tcm_sh_articles (
    id text NOT NULL,
    code text,
    number text,
    version_id text,
    chapter_id text,
    content text,
    source text,
    notes text,
    order_num text,
    created_at text,
    updated_at text
);


--
-- Name: x_benchmark_post; Type: TABLE; Schema: cms; Owner: -
--

CREATE TABLE IF NOT EXISTS cms.x_benchmark_post (
    id text NOT NULL,
    account_id text,
    title text,
    raw_text text,
    link text,
    posted_at text,
    structure_tags text,
    anatomy text,
    series text,
    heat_level text,
    status text,
    created_at text,
    updated_at text,
    show_type text,
    x_post_id text,
    like_count text,
    bookmark_count text,
    retweet_count text,
    reply_count text,
    quote_count text,
    impression_count text,
    lang text,
    post_type text,
    conversation_id text,
    metrics_synced_at text
);


--
-- Name: sh_clause; Type: TABLE; Schema: guoxue; Owner: -
--

CREATE TABLE IF NOT EXISTS guoxue.sh_clause (
    no text NOT NULL,
    chapter text,
    volume integer,
    order_idx integer,
    kangping text NOT NULL,
    song text DEFAULT ''::text NOT NULL,
    created_at timestamp with time zone DEFAULT now()
);


--
-- Name: _snapshot_meta; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem._snapshot_meta (
    snapshot_id text NOT NULL,
    source_host text NOT NULL,
    source_db text NOT NULL,
    source_schema text DEFAULT 'mem'::text NOT NULL,
    taken_at timestamp with time zone NOT NULL,
    dump_bytes bigint,
    dump_seconds numeric,
    restore_seconds numeric,
    object_count integer,
    method text,
    note text,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: TABLE _snapshot_meta; Type: COMMENT; Schema: mem; Owner: -
--

COMMENT ON TABLE mem._snapshot_meta IS '本地副本的来源快照元数据：说明这份库是哪一刻从哪个线上库拉的。表名以下划线开头，不参与业务逻辑，也不随业务迁移走。';


--
-- Name: api_key; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.api_key (
    key_hash text NOT NULL,
    user_id text NOT NULL,
    name text DEFAULT ''::text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    last_used_at timestamp with time zone
);


--
-- Name: app_user; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.app_user (
    id text NOT NULL,
    name text DEFAULT ''::text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: audit; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.audit (
    id text NOT NULL,
    user_id text NOT NULL,
    extract_id text,
    source_item_id text,
    auditor text NOT NULL,
    verdict text NOT NULL,
    findings jsonb,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: content_grant; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.content_grant (
    user_id text NOT NULL,
    content_type text NOT NULL,
    content_id text NOT NULL,
    grant_type text DEFAULT 'allow'::text NOT NULL,
    expires_at timestamp with time zone,
    note text DEFAULT ''::text NOT NULL
);


--
-- Name: content_policy; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.content_policy (
    content_type text NOT NULL,
    content_id text NOT NULL,
    visibility text DEFAULT 'public'::text NOT NULL,
    region text DEFAULT 'cn'::text NOT NULL,
    paywall text DEFAULT 'free'::text NOT NULL,
    teaser text DEFAULT 'title'::text NOT NULL,
    owner_user_id text,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: conv; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.conv (
    id text NOT NULL,
    source text NOT NULL,
    external_id text NOT NULL,
    title text DEFAULT ''::text NOT NULL,
    project text DEFAULT ''::text NOT NULL,
    cwd text DEFAULT ''::text NOT NULL,
    model text DEFAULT ''::text NOT NULL,
    created_at timestamp with time zone,
    updated_at timestamp with time zone,
    message_count integer DEFAULT 0 NOT NULL,
    snippet text DEFAULT ''::text NOT NULL,
    hash text NOT NULL,
    user_id text DEFAULT 'owner'::text NOT NULL
);


--
-- Name: conv_message; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.conv_message (
    omni_id bigint NOT NULL,
    conversation_id text NOT NULL,
    seq integer DEFAULT 0 NOT NULL,
    role text DEFAULT ''::text NOT NULL,
    kind text DEFAULT ''::text NOT NULL,
    created_at timestamp with time zone,
    text text DEFAULT ''::text NOT NULL,
    content_hash text DEFAULT ''::text NOT NULL,
    meta jsonb,
    synced_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: ctx_trace; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.ctx_trace (
    id bigint NOT NULL,
    user_id text NOT NULL,
    day date DEFAULT ((now() AT TIME ZONE 'Asia/Shanghai'::text))::date NOT NULL,
    session_id text DEFAULT ''::text NOT NULL,
    bot text DEFAULT ''::text NOT NULL,
    part integer,
    turn integer,
    step integer,
    model text DEFAULT ''::text NOT NULL,
    kind text DEFAULT 'pre-call'::text NOT NULL,
    injected jsonb DEFAULT '[]'::jsonb NOT NULL,
    injected_chars integer DEFAULT 0 NOT NULL,
    injected_tokens integer DEFAULT 0 NOT NULL,
    history_chars integer DEFAULT 0 NOT NULL,
    history_tokens integer DEFAULT 0 NOT NULL,
    system_tokens integer DEFAULT 0 NOT NULL,
    ctx_tokens integer DEFAULT 0 NOT NULL,
    ctx_limit integer,
    ctx_pct numeric(6,3),
    prompt_tokens integer,
    completion_tokens integer,
    cache_read_tokens bigint,
    cache_pct numeric(6,3),
    compaction jsonb,
    payload jsonb DEFAULT '{}'::jsonb NOT NULL,
    latency_ms integer,
    ok boolean DEFAULT true NOT NULL,
    error text DEFAULT ''::text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: ctx_trace_id_seq; Type: SEQUENCE; Schema: mem; Owner: -
--

CREATE SEQUENCE IF NOT EXISTS mem.ctx_trace_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: ctx_trace_id_seq; Type: SEQUENCE OWNED BY; Schema: mem; Owner: -
--

ALTER SEQUENCE mem.ctx_trace_id_seq OWNED BY mem.ctx_trace.id;


--
-- Name: doc; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.doc (
    path text NOT NULL,
    kind text NOT NULL,
    title text DEFAULT ''::text NOT NULL,
    body text DEFAULT ''::text NOT NULL,
    hash text NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    user_id text DEFAULT 'owner'::text NOT NULL,
    visibility text DEFAULT 'personal'::text NOT NULL,
    -- t-20261202-ca3471 文档版本化（阶段一只读）：doc_key=同一逻辑文档稳定键（topic_key 口径）；
    -- version/prev_id 为 doc_key 组内快照，编辑写回时维护属阶段二。
    doc_key text DEFAULT ''::text NOT NULL,
    version int DEFAULT 1 NOT NULL,
    prev_id text DEFAULT ''::text NOT NULL,
    CONSTRAINT doc_visibility_check CHECK ((visibility = ANY (ARRAY['public'::text, 'personal'::text])))
);


--
-- Name: doc_version; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.doc_version (
    id bigint NOT NULL,
    user_id text DEFAULT 'owner'::text NOT NULL,
    new_id text NOT NULL,
    old_id text DEFAULT ''::text NOT NULL,
    event text DEFAULT 'register'::text NOT NULL,
    title text DEFAULT ''::text NOT NULL,
    kind text DEFAULT ''::text NOT NULL,
    at timestamp with time zone,
    review_on date,
    actor text DEFAULT ''::text NOT NULL,
    source text DEFAULT ''::text NOT NULL,
    note text DEFAULT ''::text NOT NULL,
    projected_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT doc_version_event_ck CHECK ((event = ANY (ARRAY['update'::text, 'supersede'::text, 'register'::text, 'rollback'::text]))),
    CONSTRAINT doc_version_pair_ck CHECK (((old_id = ''::text) OR (old_id <> new_id)))
);


--
-- Name: supersede; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.supersede (
    superseded_id text NOT NULL,
    user_id text DEFAULT 'owner'::text NOT NULL,
    by_id text DEFAULT ''::text NOT NULL,
    reason text DEFAULT ''::text NOT NULL,
    actor text DEFAULT ''::text NOT NULL,
    ts text DEFAULT ''::text NOT NULL,
    source text DEFAULT ''::text NOT NULL,
    projected_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: doc_current; Type: VIEW; Schema: mem; Owner: -
--

CREATE OR REPLACE VIEW mem.doc_current AS
 WITH g AS (
         SELECT d.user_id,
            d.path,
            d.kind,
            d.title,
            d.updated_at,
            count(*) OVER w AS ver_n,
            max(d.updated_at) OVER w AS latest_at
           FROM mem.doc d
          WINDOW w AS (PARTITION BY d.user_id, (lower(TRIM(BOTH FROM COALESCE(d.title, ''::text)))))
        )
 SELECT g.user_id,
    g.path,
    g.kind,
    g.title,
    g.updated_at,
    (s.superseded_id IS NULL) AS is_current,
    s.by_id AS superseded_by,
    g.ver_n,
    (g.updated_at = g.latest_at) AS is_latest,
    v.review_on,
    v.old_id AS prev_id
   FROM ((g
     LEFT JOIN mem.supersede s ON (((s.superseded_id = g.path) AND (s.user_id = g.user_id))))
     LEFT JOIN LATERAL ( SELECT dv.review_on,
            dv.old_id
           FROM mem.doc_version dv
          WHERE ((dv.user_id = g.user_id) AND (dv.new_id = g.path))
          ORDER BY dv.id DESC
         LIMIT 1) v ON (true));


--
-- Name: doc_version_id_seq; Type: SEQUENCE; Schema: mem; Owner: -
--

CREATE SEQUENCE IF NOT EXISTS mem.doc_version_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: doc_version_id_seq; Type: SEQUENCE OWNED BY; Schema: mem; Owner: -
--

ALTER SEQUENCE mem.doc_version_id_seq OWNED BY mem.doc_version.id;


--
-- Name: edge; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.edge (
    src text NOT NULL,
    dst text NOT NULL,
    relation text NOT NULL,
    weight integer DEFAULT 1 NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    user_id text DEFAULT 'owner'::text NOT NULL
);


--
-- Name: entity; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.entity (
    id text NOT NULL,
    kind text DEFAULT 'ref'::text NOT NULL,
    name text DEFAULT ''::text NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    user_id text DEFAULT 'owner'::text NOT NULL
);


--
-- Name: extract; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem."extract" (
    id text NOT NULL,
    user_id text NOT NULL,
    source_item_id text NOT NULL,
    kind text NOT NULL,
    title text DEFAULT ''::text NOT NULL,
    body text DEFAULT ''::text NOT NULL,
    confidence numeric,
    coverage jsonb,
    state text DEFAULT 'extracted'::text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: gate_log; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.gate_log (
    id bigint NOT NULL,
    user_id text NOT NULL,
    source text DEFAULT 'mcp'::text NOT NULL,
    conversation_id text DEFAULT ''::text NOT NULL,
    turn integer,
    query text DEFAULT ''::text NOT NULL,
    query_hash text DEFAULT ''::text NOT NULL,
    hit_ids jsonb DEFAULT '[]'::jsonb NOT NULL,
    hit_scores jsonb DEFAULT '[]'::jsonb NOT NULL,
    count integer DEFAULT 0 NOT NULL,
    injected_chars integer DEFAULT 0 NOT NULL,
    latency_ms integer DEFAULT 0 NOT NULL,
    ok boolean DEFAULT true NOT NULL,
    error text DEFAULT ''::text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    bot text DEFAULT ''::text NOT NULL,
    stage_ms jsonb,
    client_gone boolean DEFAULT false NOT NULL,
    slow boolean DEFAULT false NOT NULL,
    recall_mode text
);


--
-- Name: gate_log_id_seq; Type: SEQUENCE; Schema: mem; Owner: -
--

CREATE SEQUENCE IF NOT EXISTS mem.gate_log_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: gate_log_id_seq; Type: SEQUENCE OWNED BY; Schema: mem; Owner: -
--

ALTER SEQUENCE mem.gate_log_id_seq OWNED BY mem.gate_log.id;


--
-- Name: graph_edge; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.graph_edge (
    src text NOT NULL,
    dst text NOT NULL,
    relation text NOT NULL,
    weight integer DEFAULT 1 NOT NULL,
    scope text DEFAULT 'public'::text NOT NULL,
    visibility text DEFAULT 'public'::text NOT NULL,
    owner_user_id text,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: graph_node; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.graph_node (
    id text NOT NULL,
    kind text DEFAULT ''::text NOT NULL,
    title text DEFAULT ''::text NOT NULL,
    ref_type text DEFAULT ''::text NOT NULL,
    ref_id text DEFAULT ''::text NOT NULL,
    scope text DEFAULT 'public'::text NOT NULL,
    visibility text DEFAULT 'public'::text NOT NULL,
    region text DEFAULT 'cn'::text NOT NULL,
    owner_user_id text,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: hindsight_trace; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.hindsight_trace (
    id bigint NOT NULL,
    user_id text NOT NULL,
    day date DEFAULT ((now() AT TIME ZONE 'Asia/Shanghai'::text))::date NOT NULL,
    session_id text DEFAULT ''::text NOT NULL,
    bot text DEFAULT ''::text NOT NULL,
    op text DEFAULT 'query'::text NOT NULL,
    endpoint text DEFAULT ''::text NOT NULL,
    req_digest text DEFAULT ''::text NOT NULL,
    req_chars integer DEFAULT 0 NOT NULL,
    latency_ms integer DEFAULT 0 NOT NULL,
    returned integer DEFAULT 0 NOT NULL,
    ok boolean DEFAULT true NOT NULL,
    error text DEFAULT ''::text NOT NULL,
    payload jsonb DEFAULT '{}'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: hindsight_trace_id_seq; Type: SEQUENCE; Schema: mem; Owner: -
--

CREATE SEQUENCE IF NOT EXISTS mem.hindsight_trace_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: hindsight_trace_id_seq; Type: SEQUENCE OWNED BY; Schema: mem; Owner: -
--

ALTER SEQUENCE mem.hindsight_trace_id_seq OWNED BY mem.hindsight_trace.id;


--
-- Name: idea; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.idea (
    id text NOT NULL,
    user_id text NOT NULL,
    title text DEFAULT ''::text NOT NULL,
    body text DEFAULT ''::text NOT NULL,
    status text DEFAULT 'open'::text NOT NULL,
    priority integer DEFAULT 2 NOT NULL,
    parent_id text,
    decision text DEFAULT ''::text NOT NULL,
    decision_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: idea_step; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.idea_step (
    id text NOT NULL,
    idea_id text NOT NULL,
    user_id text NOT NULL,
    seq integer DEFAULT 0 NOT NULL,
    title text DEFAULT ''::text NOT NULL,
    status text DEFAULT 'pending'::text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: ledger; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.ledger (
    id text NOT NULL,
    user_id text NOT NULL,
    occurred_at timestamp with time zone DEFAULT now() NOT NULL,
    amount numeric(14,2) NOT NULL,
    currency text DEFAULT 'CNY'::text NOT NULL,
    category text DEFAULT ''::text NOT NULL,
    merchant text DEFAULT ''::text NOT NULL,
    note text DEFAULT ''::text NOT NULL,
    source text DEFAULT ''::text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: lifecycle; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.lifecycle (
    source_item_id text NOT NULL,
    state text DEFAULT 'active'::text NOT NULL,
    reason text DEFAULT ''::text NOT NULL,
    actor text DEFAULT ''::text NOT NULL,
    purge_after timestamp with time zone,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: live_event; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.live_event (
    id bigint NOT NULL,
    event_id text NOT NULL,
    source text NOT NULL,
    conversation_id text NOT NULL,
    seq integer DEFAULT 0 NOT NULL,
    role text DEFAULT 'user'::text NOT NULL,
    text text DEFAULT ''::text NOT NULL,
    content_hash text DEFAULT ''::text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    received_at timestamp with time zone DEFAULT now() NOT NULL,
    reconciled_at timestamp with time zone,
    meta jsonb
);


--
-- Name: live_event_id_seq; Type: SEQUENCE; Schema: mem; Owner: -
--

CREATE SEQUENCE IF NOT EXISTS mem.live_event_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: live_event_id_seq; Type: SEQUENCE OWNED BY; Schema: mem; Owner: -
--

ALTER SEQUENCE mem.live_event_id_seq OWNED BY mem.live_event.id;


--
-- Name: live_event_archive; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.live_event_archive (
    id bigint DEFAULT nextval('mem.live_event_id_seq'::regclass) NOT NULL,
    event_id text NOT NULL,
    source text NOT NULL,
    conversation_id text NOT NULL,
    seq integer DEFAULT 0 NOT NULL,
    role text DEFAULT 'user'::text NOT NULL,
    text text DEFAULT ''::text NOT NULL,
    content_hash text DEFAULT ''::text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    received_at timestamp with time zone DEFAULT now() NOT NULL,
    reconciled_at timestamp with time zone,
    meta jsonb,
    archived_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: plan_entitlement; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.plan_entitlement (
    plan text NOT NULL,
    capability text NOT NULL,
    limit_value integer,
    period text DEFAULT 'day'::text NOT NULL
);


--
-- Name: preset_registry; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.preset_registry (
    key text NOT NULL,
    kind text DEFAULT 'doc'::text NOT NULL,
    ref text NOT NULL,
    group_name text DEFAULT 'general'::text NOT NULL,
    enabled boolean DEFAULT true NOT NULL,
    note text DEFAULT ''::text NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: prompt_library; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.prompt_library (
    id text NOT NULL,
    ref_id text DEFAULT ''::text NOT NULL,
    title text DEFAULT ''::text NOT NULL,
    description text DEFAULT ''::text NOT NULL,
    content text DEFAULT ''::text NOT NULL,
    category text DEFAULT ''::text NOT NULL,
    tags jsonb,
    params jsonb,
    is_public text DEFAULT ''::text NOT NULL,
    user_id text,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: prompt_template; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.prompt_template (
    key text NOT NULL,
    version integer DEFAULT 1 NOT NULL,
    source_type text NOT NULL,
    title text DEFAULT ''::text NOT NULL,
    description text DEFAULT ''::text NOT NULL,
    template text NOT NULL,
    output_schema jsonb,
    model text DEFAULT ''::text NOT NULL,
    temperature numeric,
    enabled boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    -- 活表 R1（t-20261207-1481f3）：recipe 执行参数（prompt_template = 准 recipe）
    selector_sql text,
    agent_post text,
    batch_size integer DEFAULT 20 NOT NULL,
    concurrency integer DEFAULT 1 NOT NULL,
    output_target text,
    retry_max integer DEFAULT 2 NOT NULL
);


--
-- Name: queue_item; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.queue_item (
    id text NOT NULL,
    user_id text NOT NULL,
    source_type text NOT NULL,
    source_id text NOT NULL,
    title text DEFAULT ''::text NOT NULL,
    summary text DEFAULT ''::text NOT NULL,
    status text DEFAULT 'pending'::text NOT NULL,
    priority integer DEFAULT 2 NOT NULL,
    score numeric,
    tags text[] DEFAULT '{}'::text[] NOT NULL,
    meta jsonb,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    processed_at timestamp with time zone
);


--
-- Name: quiz_bank; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.quiz_bank (
    qid text NOT NULL,
    version text DEFAULT 'v1'::text NOT NULL,
    scope text NOT NULL,
    pool text NOT NULL,
    qtype text NOT NULL,
    question text NOT NULL,
    answer text NOT NULL,
    answer_key text NOT NULL,
    judge_rule text NOT NULL,
    evidence text NOT NULL,
    difficulty text,
    fact_as_of date,
    review_due date GENERATED ALWAYS AS ((fact_as_of + 30)) STORED,
    active boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT quiz_bank_fact_date CHECK (((pool <> 'fact'::text) OR (fact_as_of IS NOT NULL))),
    CONSTRAINT quiz_bank_judge_rule_check CHECK ((judge_rule = ANY (ARRAY['judge_only'::text, 'all_tokens'::text, 'letter'::text]))),
    CONSTRAINT quiz_bank_pool_check CHECK ((pool = ANY (ARRAY['redline'::text, 'metric'::text, 'process'::text, 'fact'::text]))),
    CONSTRAINT quiz_bank_qtype_check CHECK ((qtype = ANY (ARRAY['judge'::text, 'short'::text, 'choice'::text]))),
    CONSTRAINT quiz_bank_scope_check CHECK ((scope = ANY (ARRAY['all'::text, 'tech'::text, 'content'::text, 'audit'::text, 'ops'::text])))
);


--
-- Name: TABLE quiz_bank; Type: COMMENT; Schema: mem; Owner: -
--

COMMENT ON TABLE mem.quiz_bank IS '每日考试题库；改题升 version 并保留旧题，不许静默改';


--
-- Name: COLUMN quiz_bank.pool; Type: COMMENT; Schema: mem; Owner: -
--

COMMENT ON COLUMN mem.quiz_bank.pool IS 'redline 红线 / metric 口径 / process 流程 / fact 事实';


--
-- Name: COLUMN quiz_bank.answer_key; Type: COMMENT; Schema: mem; Owner: -
--

COMMENT ON COLUMN mem.quiz_bank.answer_key IS '判分 token，| 分隔，all_tokens 规则要求全含';


--
-- Name: COLUMN quiz_bank.evidence; Type: COMMENT; Schema: mem; Owner: -
--

COMMENT ON COLUMN mem.quiz_bank.evidence IS '来源（file:line 或 mem id），没证据的题不准进库';


--
-- Name: COLUMN quiz_bank.fact_as_of; Type: COMMENT; Schema: mem; Owner: -
--

COMMENT ON COLUMN mem.quiz_bank.fact_as_of IS '事实类题目的答案依据日期；超过 30 天进复核队列，不自动出题';


--
-- Name: COLUMN quiz_bank.review_due; Type: COMMENT; Schema: mem; Owner: -
--

COMMENT ON COLUMN mem.quiz_bank.review_due IS 'fact_as_of + 30，自动生成';


--
-- Name: quiz_daily; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.quiz_daily (
    id bigint NOT NULL,
    day date NOT NULL,
    bot text NOT NULL,
    qid text NOT NULL,
    attempt_no integer DEFAULT 1 NOT NULL,
    is_retake boolean DEFAULT false NOT NULL,
    answered boolean DEFAULT false NOT NULL,
    answer_text text,
    correct boolean,
    score numeric(3,1),
    source text DEFAULT 'draw'::text NOT NULL,
    note text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT quiz_daily_answered CHECK ((answered OR ((correct IS NULL) AND (answer_text IS NULL)))),
    CONSTRAINT quiz_daily_attempt_no_check CHECK (((attempt_no >= 1) AND (attempt_no <= 3))),
    CONSTRAINT quiz_daily_score_check CHECK ((score = ANY (ARRAY[(0)::numeric, (1)::numeric]))),
    CONSTRAINT quiz_daily_source_check CHECK ((source = ANY (ARRAY['draw'::text, 'retake2'::text, 'retake7'::text])))
);


--
-- Name: TABLE quiz_daily; Type: COMMENT; Schema: mem; Owner: -
--

COMMENT ON TABLE mem.quiz_daily IS '每日考试成绩：每 bot 每题一行；重考另起 attempt_no';


--
-- Name: COLUMN quiz_daily.attempt_no; Type: COMMENT; Schema: mem; Owner: -
--

COMMENT ON COLUMN mem.quiz_daily.attempt_no IS '1 首发 / 2 第二日重考 / 3 第七日重考';


--
-- Name: COLUMN quiz_daily.correct; Type: COMMENT; Schema: mem; Owner: -
--

COMMENT ON COLUMN mem.quiz_daily.correct IS 'true/false；缺考为 NULL，不计正确率分母但报覆盖率';


--
-- Name: COLUMN quiz_daily.score; Type: COMMENT; Schema: mem; Owner: -
--

COMMENT ON COLUMN mem.quiz_daily.score IS '1=对，0=错，NULL=缺考';


--
-- Name: quiz_daily_id_seq; Type: SEQUENCE; Schema: mem; Owner: -
--

CREATE SEQUENCE IF NOT EXISTS mem.quiz_daily_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: quiz_daily_id_seq; Type: SEQUENCE OWNED BY; Schema: mem; Owner: -
--

ALTER SEQUENCE mem.quiz_daily_id_seq OWNED BY mem.quiz_daily.id;


--
-- Name: race_metric; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.race_metric (
    id bigint NOT NULL,
    user_id text NOT NULL,
    day date NOT NULL,
    plan text NOT NULL,
    run_id text NOT NULL,
    query_set text NOT NULL,
    set_hash text NOT NULL,
    q_total integer NOT NULL,
    hit3 integer NOT NULL,
    hit10 integer NOT NULL,
    hit3_rate numeric(5,2) NOT NULL,
    hit10_rate numeric(5,2) NOT NULL,
    empty_count integer DEFAULT 0 NOT NULL,
    empty_rate numeric(5,2) DEFAULT 0 NOT NULL,
    p50_ms integer,
    p95_ms integer,
    writeback_ok integer,
    writeback_total integer,
    writeback_rate numeric(5,2),
    subjective_avg numeric(3,2),
    subjective_n integer,
    docs integer,
    docs_gap_pct numeric(6,2),
    env text,
    invalid boolean DEFAULT false NOT NULL,
    invalid_reason text,
    note text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    hit1 integer,
    hit1_rate numeric(5,2),
    hit5 integer,
    hit5_rate numeric(5,2),
    mrr numeric(6,4),
    ndcg10 numeric(6,4),
    gate_inject_rate numeric(5,2),
    gate_false_rate numeric(5,2),
    gate_miss_rate numeric(5,2),
    inject_chars_per_q integer,
    inject_tokens_per_q integer,
    time_window_hit numeric(5,2),
    time_order_acc numeric(5,2),
    corpus_snapshot_id text,
    query_seed text,
    labelset_version text,
    service_ver text,
    judge_by text,
    subjective_dims jsonb,
    CONSTRAINT race_metric_check CHECK (((hit3 >= 0) AND (hit3 <= q_total))),
    CONSTRAINT race_metric_check1 CHECK (((hit10 >= hit3) AND (hit10 <= q_total))),
    CONSTRAINT race_metric_check2 CHECK (((empty_count >= 0) AND (empty_count <= q_total))),
    CONSTRAINT race_metric_plan_check CHECK ((plan = ANY (ARRAY['A'::text, 'B'::text]))),
    CONSTRAINT race_metric_q_total_check CHECK ((q_total > 0)),
    CONSTRAINT race_metric_subjective_avg_check CHECK (((subjective_avg >= (1)::numeric) AND (subjective_avg <= (5)::numeric)))
);


--
-- Name: TABLE race_metric; Type: COMMENT; Schema: mem; Owner: -
--

COMMENT ON TABLE mem.race_metric IS '记忆赛马 A/B 每日报表；同一天可重跑，run_id 区分，取当日最后一轮';


--
-- Name: COLUMN race_metric.plan; Type: COMMENT; Schema: mem; Owner: -
--

COMMENT ON COLUMN mem.race_metric.plan IS 'A=pg16（gate+trigram+插件写回）；B=Hindsight（内容提取+本地向量）';


--
-- Name: COLUMN race_metric.query_set; Type: COMMENT; Schema: mem; Owner: -
--

COMMENT ON COLUMN mem.race_metric.query_set IS 'temp20 / bench_v2';


--
-- Name: COLUMN race_metric.set_hash; Type: COMMENT; Schema: mem; Owner: -
--

COMMENT ON COLUMN mem.race_metric.set_hash IS '题集 sha256，口径一变 hash 必变，防止静默换题';


--
-- Name: COLUMN race_metric.hit3_rate; Type: COMMENT; Schema: mem; Owner: -
--

COMMENT ON COLUMN mem.race_metric.hit3_rate IS '0-100 百分数，不是小数';


--
-- Name: COLUMN race_metric.docs_gap_pct; Type: COMMENT; Schema: mem; Owner: -
--

COMMENT ON COLUMN mem.race_metric.docs_gap_pct IS '两套方案库规模差百分比；>30 当日不计入判定（invalid=true）';


--
-- Name: COLUMN race_metric.env; Type: COMMENT; Schema: mem; Owner: -
--

COMMENT ON COLUMN mem.race_metric.env IS '服务版本/commit/pid/缓存冷暖，用于差异归因';


--
-- Name: COLUMN race_metric.invalid; Type: COMMENT; Schema: mem; Owner: -
--

COMMENT ON COLUMN mem.race_metric.invalid IS 'true=当日作废（库规模差>30%、封禁窗口、口径不一致）';


--
-- Name: COLUMN race_metric.hit1; Type: COMMENT; Schema: mem; Owner: -
--

COMMENT ON COLUMN mem.race_metric.hit1 IS '召回：Top1 命中数（hit3/hit10 保留原名，语义不变）';


--
-- Name: COLUMN race_metric.hit1_rate; Type: COMMENT; Schema: mem; Owner: -
--

COMMENT ON COLUMN mem.race_metric.hit1_rate IS '召回：hit1 / q_total，0-100';


--
-- Name: COLUMN race_metric.hit5; Type: COMMENT; Schema: mem; Owner: -
--

COMMENT ON COLUMN mem.race_metric.hit5 IS '召回：Top5 命中数';


--
-- Name: COLUMN race_metric.hit5_rate; Type: COMMENT; Schema: mem; Owner: -
--

COMMENT ON COLUMN mem.race_metric.hit5_rate IS '召回：hit5 / q_total，0-100';


--
-- Name: COLUMN race_metric.mrr; Type: COMMENT; Schema: mem; Owner: -
--

COMMENT ON COLUMN mem.race_metric.mrr IS '召回：MRR，1/rank 均值';


--
-- Name: COLUMN race_metric.ndcg10; Type: COMMENT; Schema: mem; Owner: -
--

COMMENT ON COLUMN mem.race_metric.ndcg10 IS '召回：nDCG@10，需 0-3 分级标注';


--
-- Name: COLUMN race_metric.gate_inject_rate; Type: COMMENT; Schema: mem; Owner: -
--

COMMENT ON COLUMN mem.race_metric.gate_inject_rate IS '门控：注入率 = 实际注入 / 应注入，0-100';


--
-- Name: COLUMN race_metric.gate_false_rate; Type: COMMENT; Schema: mem; Owner: -
--

COMMENT ON COLUMN mem.race_metric.gate_false_rate IS '门控：误注入率 = 不该注入却注入 / 不该注入，0-100';


--
-- Name: COLUMN race_metric.gate_miss_rate; Type: COMMENT; Schema: mem; Owner: -
--

COMMENT ON COLUMN mem.race_metric.gate_miss_rate IS '门控：漏注入率 = 该注入未注入 / 应注入，0-100';


--
-- Name: COLUMN race_metric.inject_chars_per_q; Type: COMMENT; Schema: mem; Owner: -
--

COMMENT ON COLUMN mem.race_metric.inject_chars_per_q IS '门控成本：每次注入字符均值（injected_chars 口径）';


--
-- Name: COLUMN race_metric.inject_tokens_per_q; Type: COMMENT; Schema: mem; Owner: -
--

COMMENT ON COLUMN mem.race_metric.inject_tokens_per_q IS '门控成本：每次注入 token 均值。必须来自 provider 实测 usage；拿不到写 NULL，严禁用字符折算';


--
-- Name: COLUMN race_metric.time_window_hit; Type: COMMENT; Schema: mem; Owner: -
--

COMMENT ON COLUMN mem.race_metric.time_window_hit IS '时间线：期望文档落在时间窗且被召回的比例，0-100';


--
-- Name: COLUMN race_metric.time_order_acc; Type: COMMENT; Schema: mem; Owner: -
--

COMMENT ON COLUMN mem.race_metric.time_order_acc IS '时间线：成对先后顺序正确比例，0-100';


--
-- Name: COLUMN race_metric.corpus_snapshot_id; Type: COMMENT; Schema: mem; Owner: -
--

COMMENT ON COLUMN mem.race_metric.corpus_snapshot_id IS '复现：语料快照 sha256，两腿必须同一份';


--
-- Name: COLUMN race_metric.query_seed; Type: COMMENT; Schema: mem; Owner: -
--

COMMENT ON COLUMN mem.race_metric.query_seed IS '复现：抽题/排序种子，sha256(date|queryset_version)';


--
-- Name: COLUMN race_metric.labelset_version; Type: COMMENT; Schema: mem; Owner: -
--

COMMENT ON COLUMN mem.race_metric.labelset_version IS '复现：题集版本';


--
-- Name: COLUMN race_metric.service_ver; Type: COMMENT; Schema: mem; Owner: -
--

COMMENT ON COLUMN mem.race_metric.service_ver IS '复现：被测服务版本/commit/pid';


--
-- Name: COLUMN race_metric.judge_by; Type: COMMENT; Schema: mem; Owner: -
--

COMMENT ON COLUMN mem.race_metric.judge_by IS '主观分：第三方评委标识（审计不打分）';


--
-- Name: COLUMN race_metric.subjective_dims; Type: COMMENT; Schema: mem; Owner: -
--

COMMENT ON COLUMN mem.race_metric.subjective_dims IS '主观分五维：相关性/时效/完整性/噪声/可追溯，分开存';


--
-- Name: race_metric_id_seq; Type: SEQUENCE; Schema: mem; Owner: -
--

CREATE SEQUENCE IF NOT EXISTS mem.race_metric_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: race_metric_id_seq; Type: SEQUENCE OWNED BY; Schema: mem; Owner: -
--

ALTER SEQUENCE mem.race_metric_id_seq OWNED BY mem.race_metric.id;


--
-- Name: source_item; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.source_item (
    id text NOT NULL,
    user_id text NOT NULL,
    source text NOT NULL,
    external_id text NOT NULL,
    raw_text text,
    raw_meta jsonb,
    content_hash text NOT NULL,
    score numeric,
    state text DEFAULT 'ingest'::text NOT NULL,
    purge_after timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: subscription; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.subscription (
    id text NOT NULL,
    user_id text NOT NULL,
    plan text NOT NULL,
    status text DEFAULT 'active'::text NOT NULL,
    period_start timestamp with time zone,
    period_end timestamp with time zone,
    source text DEFAULT 'manual'::text NOT NULL,
    external_id text,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: sync_state; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.sync_state (
    name text NOT NULL,
    cursor text DEFAULT ''::text NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: task; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.task (
    id text NOT NULL,
    source text NOT NULL,
    external_id text DEFAULT ''::text NOT NULL,
    name text DEFAULT ''::text NOT NULL,
    instructions text DEFAULT ''::text NOT NULL,
    schedule_type text DEFAULT ''::text NOT NULL,
    schedule text DEFAULT ''::text NOT NULL,
    status text DEFAULT 'unknown'::text NOT NULL,
    next_run_at timestamp with time zone,
    last_run_at timestamp with time zone,
    target text DEFAULT ''::text NOT NULL,
    raw text DEFAULT '{}'::text NOT NULL,
    hash text NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    user_id text DEFAULT 'owner'::text NOT NULL
);


--
-- Name: task_board; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.task_board (
    id bigint NOT NULL,
    user_id text DEFAULT 'owner'::text NOT NULL,
    card_key text NOT NULL,
    kind text DEFAULT 'task'::text NOT NULL,
    title text NOT NULL,
    detail text DEFAULT ''::text NOT NULL,
    batch text DEFAULT ''::text NOT NULL,
    wo text DEFAULT ''::text NOT NULL,
    source text DEFAULT ''::text NOT NULL,
    anchor text DEFAULT ''::text NOT NULL,
    col text DEFAULT 'running'::text NOT NULL,
    blocked_reason text DEFAULT ''::text NOT NULL,
    owner text DEFAULT 'ai'::text NOT NULL,
    order_idx integer DEFAULT 0 NOT NULL,
    done_at timestamp with time zone,
    closed boolean DEFAULT false NOT NULL,
    payload jsonb DEFAULT '{}'::jsonb NOT NULL,
    created_by text DEFAULT ''::text NOT NULL,
    updated_by text DEFAULT ''::text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT task_board_col_ck CHECK ((col = ANY (ARRAY['running'::text, 'waiting'::text, 'attention'::text, 'done'::text, 'plan'::text]))),
    CONSTRAINT task_board_kind_ck CHECK ((kind = ANY (ARRAY['task'::text, 'plan'::text])))
);


--
-- Name: task_board_id_seq; Type: SEQUENCE; Schema: mem; Owner: -
--

CREATE SEQUENCE IF NOT EXISTS mem.task_board_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: task_board_id_seq; Type: SEQUENCE OWNED BY; Schema: mem; Owner: -
--

ALTER SEQUENCE mem.task_board_id_seq OWNED BY mem.task_board.id;


--
-- Name: task_event; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.task_event (
    id bigint NOT NULL,
    user_id text DEFAULT 'owner'::text NOT NULL,
    card_id bigint,
    card_key text DEFAULT ''::text NOT NULL,
    action text NOT NULL,
    from_col text DEFAULT ''::text NOT NULL,
    to_col text DEFAULT ''::text NOT NULL,
    actor text DEFAULT ''::text NOT NULL,
    note text DEFAULT ''::text NOT NULL,
    ok boolean DEFAULT true NOT NULL,
    error text DEFAULT ''::text NOT NULL,
    payload jsonb DEFAULT '{}'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: task_event_id_seq; Type: SEQUENCE; Schema: mem; Owner: -
--

CREATE SEQUENCE IF NOT EXISTS mem.task_event_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: task_event_id_seq; Type: SEQUENCE OWNED BY; Schema: mem; Owner: -
--

ALTER SEQUENCE mem.task_event_id_seq OWNED BY mem.task_event.id;


--
-- Name: todo; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.todo (
    id text NOT NULL,
    user_id text NOT NULL,
    title text DEFAULT ''::text NOT NULL,
    detail text DEFAULT ''::text NOT NULL,
    status text DEFAULT 'pending'::text NOT NULL,
    priority integer DEFAULT 2 NOT NULL,
    due_at timestamp with time zone,
    project text DEFAULT ''::text NOT NULL,
    source text DEFAULT ''::text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    done_at timestamp with time zone
);


--
-- Name: token_daily; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.token_daily (
    day date NOT NULL,
    bot text NOT NULL,
    calls integer DEFAULT 0 NOT NULL,
    turn_calls integer DEFAULT 0 NOT NULL,
    input_tokens bigint DEFAULT 0 NOT NULL,
    output_tokens bigint DEFAULT 0 NOT NULL,
    cache_read bigint DEFAULT 0 NOT NULL,
    cache_write bigint DEFAULT 0 NOT NULL,
    input_per_turn bigint,
    cache_ratio numeric(5,2),
    gate_calls integer DEFAULT 0 NOT NULL,
    gate_chars bigint DEFAULT 0 NOT NULL,
    gate_chars_per_turn numeric(10,2),
    compactions integer DEFAULT 0 NOT NULL,
    ctx_peak bigint,
    ctx_peak_ratio numeric(5,2),
    data_ok boolean DEFAULT true NOT NULL,
    note text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    input_per_call numeric
);


--
-- Name: TABLE token_daily; Type: COMMENT; Schema: mem; Owner: -
--

COMMENT ON TABLE mem.token_daily IS '每日 token 用量：usage.sqlite calls + audit.jsonl gate + 会话 compaction/end 三源合成；data_ok=false 表示该日 turn 用量缺失';


--
-- Name: COLUMN token_daily.input_per_call; Type: COMMENT; Schema: mem; Owner: -
--

COMMENT ON COLUMN mem.token_daily.input_per_call IS 'input_tokens / 带 usage 的 assistant/message 条数（每次模型调用的平均 input）';


--
-- Name: tombstone; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.tombstone (
    content_hash text NOT NULL,
    source text DEFAULT ''::text NOT NULL,
    external_id text DEFAULT ''::text NOT NULL,
    purged_at timestamp with time zone DEFAULT now() NOT NULL,
    note text DEFAULT ''::text NOT NULL
);


--
-- Name: usage_counter; Type: TABLE; Schema: mem; Owner: -
--

CREATE TABLE IF NOT EXISTS mem.usage_counter (
    user_id text NOT NULL,
    metric text NOT NULL,
    period text NOT NULL,
    used integer DEFAULT 0 NOT NULL
);


--
-- Name: v_ctx_daily; Type: VIEW; Schema: mem; Owner: -
--

CREATE OR REPLACE VIEW mem.v_ctx_daily AS
 SELECT user_id,
    day,
    bot,
    session_id,
    count(*) FILTER (WHERE (kind = 'pre-call'::text)) AS calls,
    COALESCE(sum(ctx_tokens) FILTER (WHERE (kind = 'pre-call'::text)), (0)::bigint) AS ctx_tokens_sum,
    COALESCE(max(ctx_tokens) FILTER (WHERE (kind = 'pre-call'::text)), 0) AS ctx_tokens_max,
    round(avg(ctx_pct) FILTER (WHERE (kind = 'pre-call'::text)), 2) AS ctx_pct_avg,
    count(*) FILTER (WHERE (kind = 'compaction'::text)) AS compaction_events,
    COALESCE(sum(prompt_tokens), (0)::bigint) AS prompt_tokens,
    COALESCE(sum(completion_tokens), (0)::bigint) AS completion_tokens,
    COALESCE(sum(cache_read_tokens), (0)::numeric) AS cache_read_tokens,
    COALESCE(sum(injected_chars), (0)::bigint) AS injected_chars
   FROM mem.ctx_trace t
  GROUP BY user_id, day, bot, session_id;


--
-- Name: v_task_board_col; Type: VIEW; Schema: mem; Owner: -
--

CREATE OR REPLACE VIEW mem.v_task_board_col AS
 SELECT user_id,
    col,
    count(*) AS cards,
    count(*) FILTER (WHERE closed) AS closed,
    min(created_at) FILTER (WHERE (NOT closed)) AS oldest_at,
    max(updated_at) AS last_touched
   FROM mem.task_board
  GROUP BY user_id, col;


--
-- Name: user_favorite id; Type: DEFAULT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.user_favorite ALTER COLUMN id SET DEFAULT nextval('app.user_favorite_id_seq'::regclass);


--
-- Name: ctx_trace id; Type: DEFAULT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.ctx_trace ALTER COLUMN id SET DEFAULT nextval('mem.ctx_trace_id_seq'::regclass);


--
-- Name: doc_version id; Type: DEFAULT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.doc_version ALTER COLUMN id SET DEFAULT nextval('mem.doc_version_id_seq'::regclass);


--
-- Name: gate_log id; Type: DEFAULT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.gate_log ALTER COLUMN id SET DEFAULT nextval('mem.gate_log_id_seq'::regclass);


--
-- Name: hindsight_trace id; Type: DEFAULT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.hindsight_trace ALTER COLUMN id SET DEFAULT nextval('mem.hindsight_trace_id_seq'::regclass);


--
-- Name: live_event id; Type: DEFAULT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.live_event ALTER COLUMN id SET DEFAULT nextval('mem.live_event_id_seq'::regclass);


--
-- Name: quiz_daily id; Type: DEFAULT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.quiz_daily ALTER COLUMN id SET DEFAULT nextval('mem.quiz_daily_id_seq'::regclass);


--
-- Name: race_metric id; Type: DEFAULT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.race_metric ALTER COLUMN id SET DEFAULT nextval('mem.race_metric_id_seq'::regclass);


--
-- Name: task_board id; Type: DEFAULT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.task_board ALTER COLUMN id SET DEFAULT nextval('mem.task_board_id_seq'::regclass);


--
-- Name: task_event id; Type: DEFAULT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.task_event ALTER COLUMN id SET DEFAULT nextval('mem.task_event_id_seq'::regclass);


--
-- Name: user_favorite user_favorite_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.user_favorite
    ADD CONSTRAINT user_favorite_pkey PRIMARY KEY (id);


--
-- Name: cms_album_image cms_album_image_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_album_image
    ADD CONSTRAINT cms_album_image_pkey PRIMARY KEY (id);


--
-- Name: cms_album cms_album_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_album
    ADD CONSTRAINT cms_album_pkey PRIMARY KEY (id);


--
-- Name: cms_book_chapters cms_book_chapters_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_book_chapters
    ADD CONSTRAINT cms_book_chapters_pkey PRIMARY KEY (id);


--
-- Name: cms_book_list_item cms_book_list_item_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_book_list_item
    ADD CONSTRAINT cms_book_list_item_pkey PRIMARY KEY (id);


--
-- Name: cms_book_list cms_book_list_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_book_list
    ADD CONSTRAINT cms_book_list_pkey PRIMARY KEY (id);


--
-- Name: cms_book cms_book_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_book
    ADD CONSTRAINT cms_book_pkey PRIMARY KEY (id);


--
-- Name: cms_brand cms_brand_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_brand
    ADD CONSTRAINT cms_brand_pkey PRIMARY KEY (id);


--
-- Name: cms_class_item cms_class_item_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_class_item
    ADD CONSTRAINT cms_class_item_pkey PRIMARY KEY (id);


--
-- Name: cms_class cms_class_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_class
    ADD CONSTRAINT cms_class_pkey PRIMARY KEY (id);


--
-- Name: cms_code cms_code_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_code
    ADD CONSTRAINT cms_code_pkey PRIMARY KEY (id);


--
-- Name: cms_comment cms_comment_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_comment
    ADD CONSTRAINT cms_comment_pkey PRIMARY KEY (id);


--
-- Name: cms_content cms_content_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_content
    ADD CONSTRAINT cms_content_pkey PRIMARY KEY (id);


--
-- Name: cms_content_widget cms_content_widget_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_content_widget
    ADD CONSTRAINT cms_content_widget_pkey PRIMARY KEY (id);


--
-- Name: cms_course cms_course_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_course
    ADD CONSTRAINT cms_course_pkey PRIMARY KEY (id);


--
-- Name: cms_folder cms_folder_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_folder
    ADD CONSTRAINT cms_folder_pkey PRIMARY KEY (id);


--
-- Name: cms_image cms_image_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_image
    ADD CONSTRAINT cms_image_pkey PRIMARY KEY (id);


--
-- Name: cms_knowledge_class cms_knowledge_class_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_knowledge_class
    ADD CONSTRAINT cms_knowledge_class_pkey PRIMARY KEY (id);


--
-- Name: cms_knowledge cms_knowledge_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_knowledge
    ADD CONSTRAINT cms_knowledge_pkey PRIMARY KEY (id);


--
-- Name: cms_lesson cms_lesson_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_lesson
    ADD CONSTRAINT cms_lesson_pkey PRIMARY KEY (id);


--
-- Name: cms_link cms_link_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_link
    ADD CONSTRAINT cms_link_pkey PRIMARY KEY (id);


--
-- Name: cms_nav_class cms_nav_class_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_nav_class
    ADD CONSTRAINT cms_nav_class_pkey PRIMARY KEY (id);


--
-- Name: cms_nav_model cms_nav_model_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_nav_model
    ADD CONSTRAINT cms_nav_model_pkey PRIMARY KEY (id);


--
-- Name: cms_nav cms_nav_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_nav
    ADD CONSTRAINT cms_nav_pkey PRIMARY KEY (id);


--
-- Name: cms_people cms_people_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_people
    ADD CONSTRAINT cms_people_pkey PRIMARY KEY (id);


--
-- Name: cms_position cms_position_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_position
    ADD CONSTRAINT cms_position_pkey PRIMARY KEY (id);


--
-- Name: cms_question_bank_item cms_question_bank_item_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_question_bank_item
    ADD CONSTRAINT cms_question_bank_item_pkey PRIMARY KEY (id);


--
-- Name: cms_question_bank cms_question_bank_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_question_bank
    ADD CONSTRAINT cms_question_bank_pkey PRIMARY KEY (id);


--
-- Name: cms_question_category_link cms_question_category_link_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_question_category_link
    ADD CONSTRAINT cms_question_category_link_pkey PRIMARY KEY (question_id, category_id);


--
-- Name: cms_question_category cms_question_category_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_question_category
    ADD CONSTRAINT cms_question_category_pkey PRIMARY KEY (id);


--
-- Name: cms_question_option cms_question_option_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_question_option
    ADD CONSTRAINT cms_question_option_pkey PRIMARY KEY (id);


--
-- Name: cms_question cms_question_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_question
    ADD CONSTRAINT cms_question_pkey PRIMARY KEY (id);


--
-- Name: cms_readbook cms_readbook_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_readbook
    ADD CONSTRAINT cms_readbook_pkey PRIMARY KEY (id);


--
-- Name: cms_relations cms_relations_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_relations
    ADD CONSTRAINT cms_relations_pkey PRIMARY KEY (id);


--
-- Name: cms_resource_class cms_resource_class_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_resource_class
    ADD CONSTRAINT cms_resource_class_pkey PRIMARY KEY (id);


--
-- Name: cms_resource cms_resource_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_resource
    ADD CONSTRAINT cms_resource_pkey PRIMARY KEY (id);


--
-- Name: cms_sentence cms_sentence_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_sentence
    ADD CONSTRAINT cms_sentence_pkey PRIMARY KEY (id);


--
-- Name: cms_site cms_site_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_site
    ADD CONSTRAINT cms_site_pkey PRIMARY KEY (id);


--
-- Name: cms_soft cms_soft_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_soft
    ADD CONSTRAINT cms_soft_pkey PRIMARY KEY (id);


--
-- Name: cms_speech cms_speech_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_speech
    ADD CONSTRAINT cms_speech_pkey PRIMARY KEY (id);


--
-- Name: cms_tag_link cms_tag_link_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_tag_link
    ADD CONSTRAINT cms_tag_link_pkey PRIMARY KEY (id);


--
-- Name: cms_tags cms_tags_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_tags
    ADD CONSTRAINT cms_tags_pkey PRIMARY KEY (id);


--
-- Name: cms_test_option cms_test_option_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_test_option
    ADD CONSTRAINT cms_test_option_pkey PRIMARY KEY (id);


--
-- Name: cms_test cms_test_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_test
    ADD CONSTRAINT cms_test_pkey PRIMARY KEY (id);


--
-- Name: cms_test_question cms_test_question_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.cms_test_question
    ADD CONSTRAINT cms_test_question_pkey PRIMARY KEY (id);


--
-- Name: compare_album compare_album_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.compare_album
    ADD CONSTRAINT compare_album_pkey PRIMARY KEY (id);


--
-- Name: compare_category compare_category_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.compare_category
    ADD CONSTRAINT compare_category_pkey PRIMARY KEY (id);


--
-- Name: compare_product compare_product_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.compare_product
    ADD CONSTRAINT compare_product_pkey PRIMARY KEY (id);


--
-- Name: compare_spec_group compare_spec_group_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.compare_spec_group
    ADD CONSTRAINT compare_spec_group_pkey PRIMARY KEY (id);


--
-- Name: compare_spec compare_spec_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.compare_spec
    ADD CONSTRAINT compare_spec_pkey PRIMARY KEY (id);


--
-- Name: compare_spec_value compare_spec_value_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.compare_spec_value
    ADD CONSTRAINT compare_spec_value_pkey PRIMARY KEY (id);


--
-- Name: compare_table_cell compare_table_cell_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.compare_table_cell
    ADD CONSTRAINT compare_table_cell_pkey PRIMARY KEY (id);


--
-- Name: compare_table_col compare_table_col_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.compare_table_col
    ADD CONSTRAINT compare_table_col_pkey PRIMARY KEY (id);


--
-- Name: compare_table compare_table_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.compare_table
    ADD CONSTRAINT compare_table_pkey PRIMARY KEY (id);


--
-- Name: compare_table_row compare_table_row_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.compare_table_row
    ADD CONSTRAINT compare_table_row_pkey PRIMARY KEY (id);


--
-- Name: sys_file sys_file_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.sys_file
    ADD CONSTRAINT sys_file_pkey PRIMARY KEY (id);


--
-- Name: tcm_doctors tcm_doctors_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.tcm_doctors
    ADD CONSTRAINT tcm_doctors_pkey PRIMARY KEY (id);


--
-- Name: tcm_sh_articles tcm_sh_articles_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.tcm_sh_articles
    ADD CONSTRAINT tcm_sh_articles_pkey PRIMARY KEY (id);


--
-- Name: x_benchmark_post x_benchmark_post_pkey; Type: CONSTRAINT; Schema: cms; Owner: -
--

ALTER TABLE ONLY cms.x_benchmark_post
    ADD CONSTRAINT x_benchmark_post_pkey PRIMARY KEY (id);


--
-- Name: sh_clause sh_clause_pkey; Type: CONSTRAINT; Schema: guoxue; Owner: -
--

ALTER TABLE ONLY guoxue.sh_clause
    ADD CONSTRAINT sh_clause_pkey PRIMARY KEY (no);


--
-- Name: _snapshot_meta _snapshot_meta_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem._snapshot_meta
    ADD CONSTRAINT _snapshot_meta_pkey PRIMARY KEY (snapshot_id);


--
-- Name: api_key api_key_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.api_key
    ADD CONSTRAINT api_key_pkey PRIMARY KEY (key_hash);


--
-- Name: app_user app_user_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.app_user
    ADD CONSTRAINT app_user_pkey PRIMARY KEY (id);


--
-- Name: audit audit_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.audit
    ADD CONSTRAINT audit_pkey PRIMARY KEY (id);


--
-- Name: content_grant content_grant_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.content_grant
    ADD CONSTRAINT content_grant_pkey PRIMARY KEY (user_id, content_type, content_id);


--
-- Name: content_policy content_policy_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.content_policy
    ADD CONSTRAINT content_policy_pkey PRIMARY KEY (content_type, content_id);


--
-- Name: conv_message conv_message_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.conv_message
    ADD CONSTRAINT conv_message_pkey PRIMARY KEY (omni_id);


--
-- Name: conv conv_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.conv
    ADD CONSTRAINT conv_pkey PRIMARY KEY (id);


--
-- Name: ctx_trace ctx_trace_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.ctx_trace
    ADD CONSTRAINT ctx_trace_pkey PRIMARY KEY (id);


--
-- Name: doc doc_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.doc
    ADD CONSTRAINT doc_pkey PRIMARY KEY (path);


--
-- Name: doc_version doc_version_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.doc_version
    ADD CONSTRAINT doc_version_pkey PRIMARY KEY (id);


--
-- Name: edge edge_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.edge
    ADD CONSTRAINT edge_pkey PRIMARY KEY (src, dst, relation);


--
-- Name: entity entity_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.entity
    ADD CONSTRAINT entity_pkey PRIMARY KEY (id);


--
-- Name: extract extract_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem."extract"
    ADD CONSTRAINT extract_pkey PRIMARY KEY (id);


--
-- Name: gate_log gate_log_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.gate_log
    ADD CONSTRAINT gate_log_pkey PRIMARY KEY (id);


--
-- Name: graph_edge graph_edge_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.graph_edge
    ADD CONSTRAINT graph_edge_pkey PRIMARY KEY (src, dst, relation);


--
-- Name: graph_node graph_node_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.graph_node
    ADD CONSTRAINT graph_node_pkey PRIMARY KEY (id);


--
-- Name: hindsight_trace hindsight_trace_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.hindsight_trace
    ADD CONSTRAINT hindsight_trace_pkey PRIMARY KEY (id);


--
-- Name: idea idea_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.idea
    ADD CONSTRAINT idea_pkey PRIMARY KEY (id);


--
-- Name: idea_step idea_step_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.idea_step
    ADD CONSTRAINT idea_step_pkey PRIMARY KEY (id);


--
-- Name: ledger ledger_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.ledger
    ADD CONSTRAINT ledger_pkey PRIMARY KEY (id);


--
-- Name: lifecycle lifecycle_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.lifecycle
    ADD CONSTRAINT lifecycle_pkey PRIMARY KEY (source_item_id);


--
-- Name: live_event live_event_event_id_key; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.live_event
    ADD CONSTRAINT live_event_event_id_key UNIQUE (event_id);


--
-- Name: live_event live_event_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.live_event
    ADD CONSTRAINT live_event_pkey PRIMARY KEY (id);


--
-- Name: plan_entitlement plan_entitlement_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.plan_entitlement
    ADD CONSTRAINT plan_entitlement_pkey PRIMARY KEY (plan, capability);


--
-- Name: preset_registry preset_registry_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.preset_registry
    ADD CONSTRAINT preset_registry_pkey PRIMARY KEY (key);


--
-- Name: prompt_library prompt_library_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.prompt_library
    ADD CONSTRAINT prompt_library_pkey PRIMARY KEY (id);


--
-- Name: prompt_template prompt_template_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.prompt_template
    ADD CONSTRAINT prompt_template_pkey PRIMARY KEY (key, version);


--
-- Name: queue_item queue_item_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.queue_item
    ADD CONSTRAINT queue_item_pkey PRIMARY KEY (id);


--
-- Name: queue_item queue_item_user_id_source_type_source_id_key; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.queue_item
    ADD CONSTRAINT queue_item_user_id_source_type_source_id_key UNIQUE (user_id, source_type, source_id);


--
-- Name: quiz_bank quiz_bank_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.quiz_bank
    ADD CONSTRAINT quiz_bank_pkey PRIMARY KEY (qid);


--
-- Name: quiz_daily quiz_daily_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.quiz_daily
    ADD CONSTRAINT quiz_daily_pkey PRIMARY KEY (id);


--
-- Name: quiz_daily quiz_daily_uniq; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.quiz_daily
    ADD CONSTRAINT quiz_daily_uniq UNIQUE (day, bot, qid, attempt_no);


--
-- Name: race_metric race_metric_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.race_metric
    ADD CONSTRAINT race_metric_pkey PRIMARY KEY (id);


--
-- Name: race_metric race_metric_uniq; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.race_metric
    ADD CONSTRAINT race_metric_uniq UNIQUE (user_id, day, plan, query_set, run_id);


--
-- Name: source_item source_item_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.source_item
    ADD CONSTRAINT source_item_pkey PRIMARY KEY (id);


--
-- Name: source_item source_item_user_id_source_external_id_key; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.source_item
    ADD CONSTRAINT source_item_user_id_source_external_id_key UNIQUE (user_id, source, external_id);


--
-- Name: subscription subscription_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.subscription
    ADD CONSTRAINT subscription_pkey PRIMARY KEY (id);


--
-- Name: supersede supersede_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.supersede
    ADD CONSTRAINT supersede_pkey PRIMARY KEY (superseded_id);


--
-- Name: sync_state sync_state_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.sync_state
    ADD CONSTRAINT sync_state_pkey PRIMARY KEY (name);


--
-- Name: task_board task_board_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.task_board
    ADD CONSTRAINT task_board_pkey PRIMARY KEY (id);


--
-- Name: task_event task_event_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.task_event
    ADD CONSTRAINT task_event_pkey PRIMARY KEY (id);


--
-- Name: task task_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.task
    ADD CONSTRAINT task_pkey PRIMARY KEY (id);


--
-- Name: todo todo_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.todo
    ADD CONSTRAINT todo_pkey PRIMARY KEY (id);


--
-- Name: token_daily token_daily_uniq; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.token_daily
    ADD CONSTRAINT token_daily_uniq UNIQUE (day, bot);


--
-- Name: tombstone tombstone_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.tombstone
    ADD CONSTRAINT tombstone_pkey PRIMARY KEY (content_hash);


--
-- Name: usage_counter usage_counter_pkey; Type: CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.usage_counter
    ADD CONSTRAINT usage_counter_pkey PRIMARY KEY (user_id, metric, period);


--
-- Name: user_favorite_dedup_uidx; Type: INDEX; Schema: app; Owner: -
--

CREATE UNIQUE INDEX user_favorite_dedup_uidx ON app.user_favorite USING btree (user_id, target_type, target_code, kind, COALESCE(color, ''::text), COALESCE(text_hash, ''::text), COALESCE(start_offset, '-1'::integer), COALESCE(end_offset, '-1'::integer)) WHERE (deleted_at IS NULL);


--
-- Name: user_favorite_recent_idx; Type: INDEX; Schema: app; Owner: -
--

CREATE INDEX IF NOT EXISTS user_favorite_recent_idx ON app.user_favorite USING btree (user_id, target_type, created_at DESC);


--
-- Name: user_favorite_target_idx; Type: INDEX; Schema: app; Owner: -
--

CREATE INDEX IF NOT EXISTS user_favorite_target_idx ON app.user_favorite USING btree (user_id, target_type, target_code);


--
-- Name: cms_album_image_uk_album_image; Type: INDEX; Schema: cms; Owner: -
--

CREATE UNIQUE INDEX cms_album_image_uk_album_image ON cms.cms_album_image USING btree (album_id, image_id);


--
-- Name: cms_book_title; Type: INDEX; Schema: cms; Owner: -
--

CREATE UNIQUE INDEX cms_book_title ON cms.cms_book USING btree (title);


--
-- Name: cms_brand_uk_brand_name; Type: INDEX; Schema: cms; Owner: -
--

CREATE UNIQUE INDEX cms_brand_uk_brand_name ON cms.cms_brand USING btree (name);


--
-- Name: cms_brand_uk_brand_slug; Type: INDEX; Schema: cms; Owner: -
--

CREATE UNIQUE INDEX cms_brand_uk_brand_slug ON cms.cms_brand USING btree (slug);


--
-- Name: cms_course_title; Type: INDEX; Schema: cms; Owner: -
--

CREATE UNIQUE INDEX cms_course_title ON cms.cms_course USING btree (title);


--
-- Name: cms_image_title; Type: INDEX; Schema: cms; Owner: -
--

CREATE UNIQUE INDEX cms_image_title ON cms.cms_image USING btree (title);


--
-- Name: cms_nav_model_title; Type: INDEX; Schema: cms; Owner: -
--

CREATE UNIQUE INDEX cms_nav_model_title ON cms.cms_nav_model USING btree (title);


--
-- Name: cms_people_id; Type: INDEX; Schema: cms; Owner: -
--

CREATE UNIQUE INDEX cms_people_id ON cms.cms_people USING btree (id);


--
-- Name: cms_people_title; Type: INDEX; Schema: cms; Owner: -
--

CREATE UNIQUE INDEX cms_people_title ON cms.cms_people USING btree (title);


--
-- Name: cms_position_uk_code; Type: INDEX; Schema: cms; Owner: -
--

CREATE UNIQUE INDEX cms_position_uk_code ON cms.cms_position USING btree (code);


--
-- Name: cms_question_bank_item_uk_bank_question; Type: INDEX; Schema: cms; Owner: -
--

CREATE UNIQUE INDEX cms_question_bank_item_uk_bank_question ON cms.cms_question_bank_item USING btree (bank_id, question_id);


--
-- Name: cms_question_title; Type: INDEX; Schema: cms; Owner: -
--

CREATE UNIQUE INDEX cms_question_title ON cms.cms_question USING btree (title);


--
-- Name: cms_relations_uk_relation; Type: INDEX; Schema: cms; Owner: -
--

CREATE UNIQUE INDEX cms_relations_uk_relation ON cms.cms_relations USING btree (source_id, source_type, target_id, target_type, relation_type);


--
-- Name: cms_resource_title; Type: INDEX; Schema: cms; Owner: -
--

CREATE UNIQUE INDEX cms_resource_title ON cms.cms_resource USING btree (title);


--
-- Name: cms_site_title; Type: INDEX; Schema: cms; Owner: -
--

CREATE UNIQUE INDEX cms_site_title ON cms.cms_site USING btree (title);


--
-- Name: cms_tag_link_uk_type_link_tag; Type: INDEX; Schema: cms; Owner: -
--

CREATE UNIQUE INDEX cms_tag_link_uk_type_link_tag ON cms.cms_tag_link USING btree (type, link_id, tag_id);


--
-- Name: cms_tags_title; Type: INDEX; Schema: cms; Owner: -
--

CREATE UNIQUE INDEX cms_tags_title ON cms.cms_tags USING btree (title);


--
-- Name: cms_test_question_uk_test_question; Type: INDEX; Schema: cms; Owner: -
--

CREATE UNIQUE INDEX cms_test_question_uk_test_question ON cms.cms_test_question USING btree (test_id, question_id);


--
-- Name: cms_test_uk_test_code; Type: INDEX; Schema: cms; Owner: -
--

CREATE UNIQUE INDEX cms_test_uk_test_code ON cms.cms_test USING btree (test_code);


--
-- Name: compare_category_uk_name; Type: INDEX; Schema: cms; Owner: -
--

CREATE UNIQUE INDEX compare_category_uk_name ON cms.compare_category USING btree (name);


--
-- Name: compare_spec_uk_category_name; Type: INDEX; Schema: cms; Owner: -
--

CREATE UNIQUE INDEX compare_spec_uk_category_name ON cms.compare_spec USING btree (category_id, name);


--
-- Name: compare_spec_value_uk_product_spec; Type: INDEX; Schema: cms; Owner: -
--

CREATE UNIQUE INDEX compare_spec_value_uk_product_spec ON cms.compare_spec_value USING btree (product_id, spec_id);


--
-- Name: compare_table_cell_uk_cell; Type: INDEX; Schema: cms; Owner: -
--

CREATE UNIQUE INDEX compare_table_cell_uk_cell ON cms.compare_table_cell USING btree (row_id, col_id);


--
-- Name: compare_table_col_uk_col_title; Type: INDEX; Schema: cms; Owner: -
--

CREATE UNIQUE INDEX compare_table_col_uk_col_title ON cms.compare_table_col USING btree (table_id, title);


--
-- Name: compare_table_uk_table_member; Type: INDEX; Schema: cms; Owner: -
--

CREATE UNIQUE INDEX compare_table_uk_table_member ON cms.compare_table USING btree (create_by, member_hash);


--
-- Name: x_benchmark_post_idx_post_x_post_id; Type: INDEX; Schema: cms; Owner: -
--

CREATE UNIQUE INDEX x_benchmark_post_idx_post_x_post_id ON cms.x_benchmark_post USING btree (x_post_id);


--
-- Name: audit_extract_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS audit_extract_idx ON mem.audit USING btree (extract_id);


--
-- Name: conv_message_conv_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS conv_message_conv_idx ON mem.conv_message USING btree (conversation_id, seq, omni_id);


--
-- Name: conv_message_created_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS conv_message_created_idx ON mem.conv_message USING btree (created_at DESC);


--
-- Name: conv_snippet_trgm; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS conv_snippet_trgm ON mem.conv USING gin (snippet public.gin_trgm_ops);


--
-- Name: conv_source_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS conv_source_idx ON mem.conv USING btree (source, updated_at DESC);


--
-- Name: conv_updated_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS conv_updated_idx ON mem.conv USING btree (updated_at DESC);


--
-- Name: conv_user_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS conv_user_idx ON mem.conv USING btree (user_id, updated_at DESC);


--
-- Name: ctx_trace_bot_day_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS ctx_trace_bot_day_idx ON mem.ctx_trace USING btree (bot, day DESC);


--
-- Name: ctx_trace_kind_day_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS ctx_trace_kind_day_idx ON mem.ctx_trace USING btree (kind, day DESC);


--
-- Name: ctx_trace_session_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS ctx_trace_session_idx ON mem.ctx_trace USING btree (session_id, created_at DESC);


--
-- Name: ctx_trace_user_day_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS ctx_trace_user_day_idx ON mem.ctx_trace USING btree (user_id, day DESC);


--
-- Name: doc_body_trgm; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS doc_body_trgm ON mem.doc USING gin (body public.gin_trgm_ops);


--
-- Name: doc_title_trgm; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS doc_title_trgm ON mem.doc USING gin (title public.gin_trgm_ops);


--
-- Name: doc_user_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS doc_user_idx ON mem.doc USING btree (user_id, updated_at DESC);


--
-- Name: doc_user_title_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS doc_user_title_idx ON mem.doc USING btree (user_id, lower(TRIM(BOTH FROM COALESCE(title, ''::text))));


--
-- Name: doc_version_new_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS doc_version_new_idx ON mem.doc_version USING btree (user_id, new_id);


--
-- Name: doc_version_pair_uk; Type: INDEX; Schema: mem; Owner: -
--

CREATE UNIQUE INDEX doc_version_pair_uk ON mem.doc_version USING btree (user_id, new_id, event, old_id);


--
-- Name: doc_version_review_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS doc_version_review_idx ON mem.doc_version USING btree (review_on) WHERE (review_on IS NOT NULL);


--
-- Name: doc_visibility_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS doc_visibility_idx ON mem.doc USING btree (visibility, kind, updated_at DESC);


--
-- Name: extract_source_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS extract_source_idx ON mem."extract" USING btree (source_item_id);


--
-- Name: extract_user_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS extract_user_idx ON mem."extract" USING btree (user_id, state);


--
-- Name: gate_log_bot_day_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS gate_log_bot_day_idx ON mem.gate_log USING btree (bot, created_at DESC);


--
-- Name: gate_log_created_at_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS gate_log_created_at_idx ON mem.gate_log USING btree (created_at DESC);


--
-- Name: gate_log_fallback_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS gate_log_fallback_idx ON mem.gate_log USING btree (user_id, created_at DESC) WHERE ((recall_mode = 'conversation_fallback'::text) AND ok);


--
-- Name: gate_log_time_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS gate_log_time_idx ON mem.gate_log USING btree (created_at DESC);


--
-- Name: gate_log_user_time_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS gate_log_user_time_idx ON mem.gate_log USING btree (user_id, created_at DESC);


--
-- Name: graph_edge_dst; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS graph_edge_dst ON mem.graph_edge USING btree (dst);


--
-- Name: graph_edge_src; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS graph_edge_src ON mem.graph_edge USING btree (src);


--
-- Name: hindsight_trace_op_day_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS hindsight_trace_op_day_idx ON mem.hindsight_trace USING btree (op, day DESC);


--
-- Name: hindsight_trace_user_day_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS hindsight_trace_user_day_idx ON mem.hindsight_trace USING btree (user_id, day DESC);


--
-- Name: idea_step_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS idea_step_idx ON mem.idea_step USING btree (idea_id, seq);


--
-- Name: idea_user_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS idea_user_idx ON mem.idea USING btree (user_id, status, updated_at DESC);


--
-- Name: ledger_user_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS ledger_user_idx ON mem.ledger USING btree (user_id, occurred_at DESC);


--
-- Name: live_event_archive_archived_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS live_event_archive_archived_idx ON mem.live_event_archive USING btree (archived_at);


--
-- Name: live_event_archive_conv_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS live_event_archive_conv_idx ON mem.live_event_archive USING btree (conversation_id, created_at);


--
-- Name: live_event_conv_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS live_event_conv_idx ON mem.live_event USING btree (conversation_id, seq, id);


--
-- Name: live_event_recent_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS live_event_recent_idx ON mem.live_event USING btree (received_at DESC);


--
-- Name: prompt_library_category_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS prompt_library_category_idx ON mem.prompt_library USING btree (category);


--
-- Name: prompt_library_ref_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS prompt_library_ref_idx ON mem.prompt_library USING btree (ref_id);


--
-- Name: prompt_template_source_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS prompt_template_source_idx ON mem.prompt_template USING btree (source_type, enabled);


--
-- Name: queue_source_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS queue_source_idx ON mem.queue_item USING btree (source_type, source_id);


--
-- Name: queue_user_status_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS queue_user_status_idx ON mem.queue_item USING btree (user_id, status, priority, created_at);


--
-- Name: quiz_bank_pool_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS quiz_bank_pool_idx ON mem.quiz_bank USING btree (active, pool, scope);


--
-- Name: quiz_daily_bot_day_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS quiz_daily_bot_day_idx ON mem.quiz_daily USING btree (bot, day DESC);


--
-- Name: quiz_daily_bot_qid_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS quiz_daily_bot_qid_idx ON mem.quiz_daily USING btree (bot, qid, day DESC);


--
-- Name: race_metric_day_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS race_metric_day_idx ON mem.race_metric USING btree (day DESC, plan);


--
-- Name: source_item_hash_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS source_item_hash_idx ON mem.source_item USING btree (content_hash);


--
-- Name: source_item_user_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS source_item_user_idx ON mem.source_item USING btree (user_id, state, score DESC);


--
-- Name: subscription_user_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS subscription_user_idx ON mem.subscription USING btree (user_id, status, period_end DESC);


--
-- Name: supersede_user_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS supersede_user_idx ON mem.supersede USING btree (user_id, superseded_id);


--
-- Name: task_board_card_key_ux; Type: INDEX; Schema: mem; Owner: -
--

CREATE UNIQUE INDEX task_board_card_key_ux ON mem.task_board USING btree (user_id, card_key);


--
-- Name: task_board_col_order_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS task_board_col_order_idx ON mem.task_board USING btree (user_id, col, order_idx, id);


--
-- Name: task_board_done_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS task_board_done_idx ON mem.task_board USING btree (user_id, done_at DESC);


--
-- Name: task_board_wo_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS task_board_wo_idx ON mem.task_board USING btree (wo, card_key);


--
-- Name: task_event_action_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS task_event_action_idx ON mem.task_event USING btree (action, created_at DESC);


--
-- Name: task_event_card_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS task_event_card_idx ON mem.task_event USING btree (card_id, created_at DESC);


--
-- Name: task_event_day_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS task_event_day_idx ON mem.task_event USING btree (((created_at AT TIME ZONE 'Asia/Shanghai'::text)) DESC);


--
-- Name: task_source_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS task_source_idx ON mem.task USING btree (source);


--
-- Name: task_status_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS task_status_idx ON mem.task USING btree (status);


--
-- Name: task_user_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS task_user_idx ON mem.task USING btree (user_id, status);


--
-- Name: todo_user_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS todo_user_idx ON mem.todo USING btree (user_id, status, due_at);


--
-- Name: token_daily_day_idx; Type: INDEX; Schema: mem; Owner: -
--

CREATE INDEX IF NOT EXISTS token_daily_day_idx ON mem.token_daily USING btree (day DESC);


--
-- Name: quiz_daily quiz_daily_qid_fkey; Type: FK CONSTRAINT; Schema: mem; Owner: -
--

ALTER TABLE ONLY mem.quiz_daily
    ADD CONSTRAINT quiz_daily_qid_fkey FOREIGN KEY (qid) REFERENCES mem.quiz_bank(qid);


--
-- PostgreSQL database dump complete
--;

-- ── schema-conv-messages.sql ──
-- Full conversation messages, mirrored from omnihist into the online memory DB.
-- omni_id is the source SQLite row id and is the incremental sync cursor.
create table if not exists mem.conv_message (
  omni_id bigint primary key,
  conversation_id text not null,
  seq integer not null default 0,
  role text not null default '',
  kind text not null default '',
  created_at timestamptz,
  text text not null default '',
  content_hash text not null default '',
  meta jsonb,
  synced_at timestamptz not null default now()
);

create index if not exists conv_message_conv_idx
  on mem.conv_message (conversation_id, seq, omni_id);
create index if not exists conv_message_created_idx
  on mem.conv_message (created_at desc);

-- ── schema-entitlements.sql ──
-- P0 identity/entitlement skeleton
create table if not exists mem.content_policy (
  content_type text not null,
  content_id text not null,
  visibility text not null default 'public',   -- public|login|vip|denied
  region text not null default 'cn',           -- cn|overseas
  paywall text not null default 'free',        -- free|points|vip
  teaser text not null default 'title',        -- title|summary|none
  owner_user_id text,
  updated_at timestamptz not null default now(),
  primary key (content_type, content_id)
);

create table if not exists mem.content_grant (
  user_id text not null,
  content_type text not null,
  content_id text not null,
  grant_type text not null default 'allow',    -- allow|deny
  expires_at timestamptz,
  note text not null default '',
  primary key (user_id, content_type, content_id)
);

create table if not exists mem.plan_entitlement (
  plan text not null,
  capability text not null,
  limit_value integer,
  period text not null default 'day',
  primary key (plan, capability)
);

create table if not exists mem.subscription (
  id text primary key,
  user_id text not null,
  plan text not null,
  status text not null default 'active',       -- active|past_due|canceled|expired
  period_start timestamptz,
  period_end timestamptz,
  source text not null default 'manual',
  external_id text,
  created_at timestamptz not null default now()
);
create index if not exists subscription_user_idx on mem.subscription (user_id, status, period_end desc);

create table if not exists mem.usage_counter (
  user_id text not null,
  metric text not null,
  period text not null,
  used integer not null default 0,
  primary key (user_id, metric, period)
);

insert into mem.plan_entitlement (plan, capability, limit_value, period) values
  ('free','read_overseas',0,'total'),
  ('free','search',50,'day'),
  ('free','ai_chat',20,'day'),
  ('free','download',3,'day'),
  ('vip','read_overseas',1,'total'),
  ('vip','search',null,'day'),
  ('vip','ai_chat',500,'day'),
  ('vip','download',50,'day'),
  ('team','read_overseas',1,'total'),
  ('team','search',null,'day'),
  ('team','ai_chat',2000,'day'),
  ('team','download',200,'day')
on conflict (plan, capability) do update
  set limit_value = excluded.limit_value, period = excluded.period;

-- ── schema-ideas-todos-ledger.sql ──
-- ideas / todos / ledger for zhishu-memory
create table if not exists mem.idea (
  id text primary key,
  user_id text not null,
  title text not null default '',
  body text not null default '',
  status text not null default 'open',      -- open|planning|planned|executing|review|done
  priority integer not null default 2,
  parent_id text,
  decision text not null default '',
  decision_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists idea_user_idx on mem.idea (user_id, status, updated_at desc);

create table if not exists mem.idea_step (
  id text primary key,
  idea_id text not null,
  user_id text not null,
  seq integer not null default 0,
  title text not null default '',
  status text not null default 'pending',    -- pending|doing|done|blocked
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists idea_step_idx on mem.idea_step (idea_id, seq);

create table if not exists mem.todo (
  id text primary key,
  user_id text not null,
  title text not null default '',
  detail text not null default '',
  status text not null default 'pending',    -- pending|doing|done|canceled
  priority integer not null default 2,
  due_at timestamptz,
  project text not null default '',
  source text not null default '',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  done_at timestamptz
);
create index if not exists todo_user_idx on mem.todo (user_id, status, due_at);

create table if not exists mem.ledger (
  id text primary key,
  user_id text not null,
  occurred_at timestamptz not null default now(),
  amount numeric(14,2) not null,
  currency text not null default 'CNY',
  category text not null default '',
  merchant text not null default '',
  note text not null default '',
  source text not null default '',
  created_at timestamptz not null default now()
);
create index if not exists ledger_user_idx on mem.ledger (user_id, occurred_at desc);

-- ── schema-lifecycle.sql ──
-- data lifecycle: source / extract / audit / trash / tombstone
create table if not exists mem.source_item (
  id text primary key,
  user_id text not null,
  source text not null,
  external_id text not null,
  raw_text text,
  raw_meta jsonb,
  content_hash text not null,
  score numeric,
  state text not null default 'ingest',
  purge_after timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (user_id, source, external_id)
);
create index if not exists source_item_user_idx on mem.source_item (user_id, state, score desc);
create index if not exists source_item_hash_idx on mem.source_item (content_hash);

create table if not exists mem.extract (
  id text primary key,
  user_id text not null,
  source_item_id text not null,
  kind text not null,
  title text not null default '',
  body text not null default '',
  confidence numeric,
  coverage jsonb,
  state text not null default 'extracted',
  created_at timestamptz not null default now()
);
create index if not exists extract_source_idx on mem.extract (source_item_id);
create index if not exists extract_user_idx on mem.extract (user_id, state);

create table if not exists mem.audit (
  id text primary key,
  user_id text not null,
  extract_id text,
  source_item_id text,
  auditor text not null,
  verdict text not null,
  findings jsonb,
  created_at timestamptz not null default now()
);
create index if not exists audit_extract_idx on mem.audit (extract_id);

create table if not exists mem.lifecycle (
  source_item_id text primary key,
  state text not null default 'active',
  reason text not null default '',
  actor text not null default '',
  purge_after timestamptz,
  updated_at timestamptz not null default now()
);

create table if not exists mem.tombstone (
  content_hash text primary key,
  source text not null default '',
  external_id text not null default '',
  purged_at timestamptz not null default now(),
  note text not null default ''
);

-- ── schema-live-events.sql ──
-- Live events captured at the turn boundary by hooks/MCP/skills.
-- Kept separate from omnihist-mirrored messages so a later sync can reconcile
-- without double counting.
create table if not exists mem.live_event (
  id bigserial primary key,
  event_id text not null unique,
  source text not null,
  conversation_id text not null,
  seq integer not null default 0,
  role text not null default 'user',
  text text not null default '',
  content_hash text not null default '',
  created_at timestamptz not null default now(),
  received_at timestamptz not null default now(),
  reconciled_at timestamptz,
  meta jsonb
);

create index if not exists live_event_conv_idx
  on mem.live_event (conversation_id, seq, id);
create index if not exists live_event_recent_idx
  on mem.live_event (received_at desc);

-- ── schema-queue.sql ──
-- unified ingestion queue for all sources
create table if not exists mem.queue_item (
  id text primary key,
  user_id text not null,
  source_type text not null,
  source_id text not null,
  title text not null default '',
  summary text not null default '',
  status text not null default 'pending',   -- pending|processing|ready|failed|skipped|canceled
  priority integer not null default 2,
  score numeric,
  tags text[] not null default '{}',
  meta jsonb,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  processed_at timestamptz,
  unique (user_id, source_type, source_id)
);
create index if not exists queue_user_status_idx on mem.queue_item (user_id, status, priority, created_at);
create index if not exists queue_source_idx on mem.queue_item (source_type, source_id);

-- ── migrations/2026-11-14-gate-log.sql ──
-- mem.gate_log：每次 gate 的召回日志（数据飞轮看板埋点）
-- 迁移日期：2026-11-14
-- 归属：memory-mcp（mem 库）
-- 幂等：可重复执行；已存在表 / 索引 / 函数时原样跳过
-- 回滚：见 2026-11-14-gate-log-rollback.sql
--
-- 说明：
--   1. 只新增一张表与两个索引，不改任何既有表结构；
--   2. id 用 bigserial，写入方（service.gate）只 insert 不 update；
--   3. query 原文照存（审计需要逐轮归因），query_hash 用 sha256 便于去重统计；
--   4. hit_ids / hit_scores 用 jsonb 数组，空召回时是 '[]'；
--   5. ok=false 记失败原因在 error 里，看板据此算空召回率与失败率。

create table if not exists mem.gate_log (
  id              bigserial primary key,
  user_id         text        not null,
  source          text        not null default 'mcp',
  conversation_id text        not null default '',
  turn            integer,
  query           text        not null default '',
  query_hash      text        not null default '',
  hit_ids         jsonb       not null default '[]'::jsonb,
  hit_scores      jsonb       not null default '[]'::jsonb,
  count           integer     not null default 0,
  injected_chars  integer     not null default 0,
  latency_ms      integer     not null default 0,
  ok              boolean     not null default true,
  error           text        not null default '',
  created_at      timestamptz not null default now()
);

create index if not exists gate_log_user_time_idx
  on mem.gate_log (user_id, created_at desc);

create index if not exists gate_log_time_idx
  on mem.gate_log (created_at desc);

-- ── migrations/2026-11-14-metric.sql ──
-- mem.flywheel_metric：飞轮指标日打点（草稿 v3，未执行，schema 变更待用户批红）
-- 迁移日期：2026-11-14
-- 归属：memory-mcp（mem 库）
-- 幂等：可重复执行；已存在则跳过
-- 回滚：见 2026-11-14-metric-rollback.sql
--
-- v3：按总经理 2026-11-14 23:3x 约束收缩——不新建一堆表，只加这一张。
--   原先草稿里的 metric_def / metric_run / metric_daily 全部去掉，指标名与批次都放进 dim。
--
-- 关键约定（采集脚本必须遵守，否则比率聚错）：
--   * value 存指标值本身（比率存 0.05，不存 5）；
--   * n 存分母样本量（写回 101 次挂 5 次 → value=0.0495, n=101）；
--   * 跨日/跨维度算比率必须 sum(value*n)/sum(n)，不能 avg(value)，也不能 sum(value)；
--   * 计数类指标 n 留 0，value 直接存次数。
--
-- 同日复跑（流量/定锚/定锚复跑）不覆盖历史：
--   dim 里带批次，如 {"scope":"fixed","run":"20261114T2325"}，唯一键含 dim_hash，
--   复跑是新增行；看板聚合只取 is_canonical=true 的那一行（换口径时把旧行置 false）。
--
-- 隔离：带 user_id，读写必须 where user_id = <当前身份>（AGENTS.md 二·六）。

create table if not exists mem.flywheel_metric (
  id           bigserial   primary key,
  user_id      text        not null,
  day          date        not null,                  -- 指标归属日，按 Asia/Shanghai 切日
  metric       text        not null,                   -- 点分小写：gate.hit_rate / writeback.fail_rate
  value        numeric     not null,                   -- 指标值（比率 0~1）
  n            integer     not null default 0,         -- 分母样本量
  dim          jsonb       not null default '{}'::jsonb, -- {"scope":"fixed","run":"20261114T2325","kind":"report"}
  dim_hash     text        not null default '',        -- md5(dim 规范序列化)，唯一键用（jsonb 无 btree 默认族）
  is_canonical boolean     not null default true,      -- 同日同 metric 的官方口径批次
  source       text        not null default '',        -- 采集脚本 + 关键参数：scripts/flywheel_eval.py --set
  updated_at   timestamptz not null default now()
);

-- 同一天同一指标同一维度只留一行：重跑脚本是 upsert 覆盖，不产生重复点
create unique index if not exists flywheel_metric_key_idx
  on mem.flywheel_metric (user_id, day, metric, dim_hash);

create index if not exists flywheel_metric_day_idx
  on mem.flywheel_metric (user_id, day desc);

create index if not exists flywheel_metric_metric_idx
  on mem.flywheel_metric (metric, day desc);

comment on table mem.flywheel_metric is '飞轮指标日打点：一行=日×指标×维度，复跑按 dim 区分，is_canonical 定官方口径';
comment on column mem.flywheel_metric.n is '分母样本量；比率跨期聚合必须 sum(value*n)/sum(n)';

-- 看板取「某天官方口径全指标」
-- select metric, value, n, dim->>'scope' as scope
-- from mem.flywheel_metric
-- where user_id = $1 and day = date '2026-11-14' and is_canonical
-- order by metric;

-- 周/月比率（禁止 avg）
-- select metric, sum(value*n)/nullif(sum(n),0) as rate
-- from mem.flywheel_metric
-- where user_id = $1 and metric = 'writeback.fail_rate' and is_canonical
--   and day >= date '2026-11-07' and day < date '2026-11-14'
-- group by 1;

-- ── migrations/2026-11-14-search-cn-indexes.sql ──
-- 中文检索（pg_trgm）索引：配合 service.search_personal 的多词 AND 过滤 + similarity 排序
-- 迁移日期：2026-11-14
-- 归属：memory-mcp（mem 库）
-- 幂等：全部 create index if not exists，可重复执行
-- 回滚：见 2026-11-14-search-cn-indexes-rollback.sql
--
-- 背景（2026-11-14 只读探测结果）：
--   1. pg_available_extensions 里与中文检索相关的只有 pg_trgm 1.6（已安装）；
--      pg_jieba / zhparser / vector 均无，做不了 tsvector 中文分词，
--      所以路线定为 pg_trgm + similarity/word_similarity 排序，ilike 仍作过滤层；
--   2. mem.doc(title, body)、mem.conv(snippet) 的 trgm 索引在本迁移之前已存在，
--      本迁移只补新查询真正需要、库里还缺的三项：
--      - mem.conv.title 的 trgm 索引（新查询会 title ilike 过滤会话标题）；
--      - mem.conv 上 coalesce(snippet,'') 的表达式 trgm 索引
--        （新查询为防 NULL 传引用 coalesce，普通 snippet 索引用不上该表达式）；
--      - 两张表的统计信息重算，让规划器按新分布选索引。

create extension if not exists pg_trgm;

-- mem.doc：标题 / 正文多词过滤（已存在则跳过，不重建）
create index if not exists doc_title_trgm on mem.doc using gin (title gin_trgm_ops);
create index if not exists doc_body_trgm  on mem.doc using gin (body gin_trgm_ops);

-- mem.conv：会话标题 / 正文片段多词过滤
create index if not exists conv_title_trgm on mem.conv using gin (title gin_trgm_ops);
create index if not exists conv_snippet_trgm on mem.conv using gin (snippet gin_trgm_ops);
create index if not exists conv_snippet_coalesce_trgm
  on mem.conv using gin ((coalesce(snippet, '')) gin_trgm_ops);

analyze mem.doc;
analyze mem.conv;

-- ── migrations/2026-11-15-activity-block.sql ──
-- 时间台账三层模型：activity（活动实体）/ activity_log（时间块）/ tag + activity_log_tag
-- 迁移日期：2026-11-15
-- 归属：zhishu 库的 growth schema（不是 mem 库；growth.time_entry 等既有表都在这里）
-- 幂等：全部 if not exists / create or replace，重复执行不报错
-- 回滚：见 2026-11-15-activity-block-rollback.sql
--
-- 唯一真源（内容副总 2026-11-15 定）：
--   activity_log 是唯一写入真源；growth.time_entry 立刻停写、保留只读、标 deprecated、一条不删。
--   迁移窗口内 growth_day 走 growth.v_day_blocks 合并读（历史 time_entry + 新块），
--   迁完切新表，v_day_blocks 保留为过渡视图。
--
-- user_id 隔离（AGENTS.md 二·六）：每张表都带 user_id，复合主键/外键都含 user_id。
--
-- ⚠ 灌种子的顺序（下一个接手的人注意）：activity.parent_id 是自引用外键，
--   必须先插父节点再插子节点（例：先 growth，再 growth.iterate_bot）；
--   顺序反了会撞 activity_parent_fk。实测撞过一次，别重蹈。
-- ⚠ 实体总数上限 30 条/用户，由 activity_cap 触发器强制；第 31 条直接报错。

-- ---------- 1. 活动实体 ----------
-- id 用稳定 slug（sport.racket.badminton），可读、可跨环境对齐；层级用 parent_id 自引用。
create table if not exists growth.activity (
  id                text        not null,
  user_id           text        not null,
  name              text        not null,
  parent_id         text,
  default_dimension text        not null default '场景',
  default_tags      jsonb       not null default '{}'::jsonb,
  sort_order        integer     not null default 100,
  archived_at       timestamptz,
  created_at        timestamptz not null default now(),
  updated_at        timestamptz not null default now(),
  constraint activity_pkey primary key (user_id, id),
  constraint activity_parent_fk foreign key (user_id, parent_id)
    references growth.activity (user_id, id) on delete restrict,
  constraint activity_name_len check (char_length(btrim(name)) between 1 and 40),
  constraint activity_self_parent check (parent_id is null or parent_id <> id)
);

comment on table growth.activity is
  '活动实体（层级树）。总数上限 30 条/用户，由 activity_cap 触发器强制；超过即报错，不静默截断。';

-- 实体总数 ≤30：触发器兜底，插入第 31 条直接失败。
create or replace function growth.activity_cap() returns trigger
language plpgsql as $$
begin
  if (select count(*) from growth.activity a
        where a.user_id = new.user_id and a.archived_at is null) >= 30 then
    raise exception 'activity 实体已达上限 30 条（user_id=%），请先归档或复用', new.user_id;
  end if;
  return new;
end $$;

drop trigger if exists activity_cap on growth.activity;
create trigger activity_cap before insert on growth.activity
  for each row execute function growth.activity_cap();

-- ---------- 2. 时间块 ----------
-- 出门与回家是一块的两头，不单记；end_at 必须晚于 start_at，跨天由调用方切成两块。
create table if not exists growth.activity_log (
  id           bigserial   primary key,
  user_id      text        not null,
  activity_id  text        not null,
  start_at     timestamptz not null,
  end_at       timestamptz not null,
  duration_min integer     generated always as
                 ((floor(extract(epoch from (end_at - start_at)) / 60))::integer) stored,
  status       text        not null default '计划',
  note         text        not null default '',
  source       text        not null default 'mcp',
  created_at   timestamptz not null default now(),
  updated_at   timestamptz not null default now(),
  constraint activity_log_span check (end_at > start_at),
  constraint activity_log_status check (status in ('计划', '实做', '未记')),
  constraint activity_log_activity_fk foreign key (user_id, activity_id)
    references growth.activity (user_id, id) on delete restrict
);

comment on table growth.activity_log is
  '时间块（唯一写入真源）。duration_min 由 start/end 生成，不手填；出门与回家是同一块的两头。';

create index if not exists activity_log_user_start_idx
  on growth.activity_log (user_id, start_at desc);
create index if not exists activity_log_start_idx
  on growth.activity_log (start_at desc);
create index if not exists activity_log_activity_idx
  on growth.activity_log (user_id, activity_id, start_at desc);

-- ---------- 3. 标签 ----------
-- 五个固定维度，不多不少；同维度同名标签在用户内唯一。
create table if not exists growth.tag (
  id         bigserial   primary key,
  user_id    text        not null,
  dimension  text        not null,
  name       text        not null,
  created_at timestamptz not null default now(),
  constraint tag_dimension check (dimension in ('场景', '同行', '能量', '资本', '质量')),
  constraint tag_name_len check (char_length(btrim(name)) between 1 and 24),
  constraint tag_user_name_uniq unique (user_id, dimension, name),
  constraint tag_user_id_uniq unique (user_id, id)
);

comment on table growth.tag is
  '标签。五个固定维度：场景／同行／能量／资本／质量；维度取值由 tag_dimension 约束挡住。';

create table if not exists growth.activity_log_tag (
  user_id text   not null,
  log_id  bigint not null,
  tag_id  bigint not null,
  constraint activity_log_tag_pkey primary key (user_id, log_id, tag_id),
  constraint activity_log_tag_log_fk foreign key (log_id)
    references growth.activity_log (id) on delete cascade,
  constraint activity_log_tag_tag_fk foreign key (user_id, tag_id)
    references growth.tag (user_id, id) on delete cascade
);

-- ---------- 4. 过渡视图：迁移窗口合并读 ----------
-- growth_day 在迁移窗口内读这个视图：历史 time_entry（只读） + 新 activity_log。
--
-- data_anomaly 说明（内容副总 2026-11-15 口径）：
--   历史坏行不改、不修，只在读侧标出来，让看数的人知道这行为什么没有时长。
--   ''                正常
--   'end_before_start' 历史行 end <= start（例：growth.time_entry id=12，actual_end 01:31 < actual_start 09:00）
--   'missing_time'     历史行缺一头时间（planned/actual 都没配齐）
--   要不要修那几行，等用户自己定。
create or replace view growth.v_day_blocks as
  select a.user_id,
         'activity_log'::text                      as src,
         a.id::text                                as ref_id,
         a.activity_id                             as activity_id,
         a.start_at                                as start_at,
         a.end_at                                  as end_at,
         a.duration_min                            as duration_min,
         a.status                                  as status,
         a.note                                    as note,
         ''::text                                  as data_anomaly
    from growth.activity_log a
  union all
  select t.user_id,
         'time_entry'::text                        as src,
         t.id::text                                as ref_id,
         'legacy.' || coalesce(nullif(t.kind, ''), 'time_entry') as activity_id,
         coalesce(t.actual_start, t.planned_start) as start_at,
         coalesce(t.actual_end, t.planned_end)     as end_at,
         case
           when coalesce(t.actual_start, t.planned_start) is not null
            and coalesce(t.actual_end, t.planned_end) is not null
            -- 历史数据里有 actual_end < actual_start 的坏行（id=12），必须留在 null，
            -- 否则合并读会出现负时长，把当天总时长算小。
            and coalesce(t.actual_end, t.planned_end) > coalesce(t.actual_start, t.planned_start)
           then (floor(extract(epoch from (
                  coalesce(t.actual_end, t.planned_end) - coalesce(t.actual_start, t.planned_start)
                )) / 60))::integer
           else null
         end                                       as duration_min,
         t.status                                  as status,
         coalesce(t.note, '')                      as note,
         case
           when coalesce(t.actual_start, t.planned_start) is null
             or coalesce(t.actual_end, t.planned_end) is null then 'missing_time'
           when coalesce(t.actual_end, t.planned_end) <= coalesce(t.actual_start, t.planned_start)
             then 'end_before_start'
           else ''
         end                                       as data_anomaly
    from growth.time_entry t;

comment on view growth.v_day_blocks is
  '迁移窗口的合并读视图：新 activity_log + 历史 time_entry。切换完成后只读 activity_log，视图留作对账。data_anomaly 标出历史坏行，坏行本身不修。';

-- 异常清单：谁身上有坏数据，一眼看全，不改原表。
create or replace view growth.v_time_entry_anomalies as
  select user_id, id, kind, title, status,
         planned_start, planned_end, actual_start, actual_end,
         case
           when coalesce(actual_start, planned_start) is null
             or coalesce(actual_end, planned_end) is null then 'missing_time'
           else 'end_before_start'
         end as data_anomaly
    from growth.time_entry
   where coalesce(actual_start, planned_start) is null
      or coalesce(actual_end, planned_end) is null
      or coalesce(actual_end, planned_end) <= coalesce(actual_start, planned_start);

comment on view growth.v_time_entry_anomalies is
  '历史 time_entry 异常清单（缺时间 / end<=start）。只读清单，不修原表；修不修由用户定。';


-- ---------- 5. 旧表标 deprecated（只加注释，不删不改结构） ----------
comment on table growth.time_entry is
  'DEPRECATED 2026-11-15：只读历史，勿写。唯一写入真源已切到 growth.activity_log；新代码不许再 insert 这里。';

-- ── migrations/2026-11-15-guoxue-sh-annotation-song.sql ──
-- 伤寒论·注解补宋本对照列：guoxue.sh_annotation.song
-- 迁移日期：2026-11-15
-- 归属：api（zhishu 库）
-- 幂等：add column if not exists；索引用 if not exists；可重复执行
-- 回滚：见 2026-11-15-guoxue-sh-annotation-song-rollback.sql
--
-- 背景：源头 records.json 里 766 条记录带 song（宋本对照），
--   其中 398 条是 kind='原文'（已入 sh_clause.song），
--   另 368 条散在各家注解里（陈逊斋 118、苏世屏 102、张长恩 75、胡希恕 72、何庆勇 1），
--   首版表结构没有这一列，按 A 口径「保留宋本数据」必须补上，否则等于改源数据。

alter table guoxue.sh_annotation
  add column if not exists song text not null default '';

-- 按 song 非空筛选用；368/12714 的行数占比很低，用条件索引足够
create index if not exists sh_annotation_song_nonempty_idx
  on guoxue.sh_annotation (clause_no)
  where song <> '';

-- ── migrations/2026-11-15-guoxue-sh.sql ──
-- 伤寒论·条文注解：新建 guoxue schema（三张表 + 索引）
-- 迁移日期：2026-11-15
-- 归属：api（zhishu 库）
-- 幂等：schema / 表 / 索引全部 if not exists，重复执行不报错
-- 回滚：见 2026-11-15-guoxue-sh-rollback.sql
--
-- 边界：只新增 schema guoxue 里的对象；不碰 cms / growth / wealth / gov / public 任何对象。
--
-- 全文检索选型理由（实测，不是照抄）：
--   本库没有中文分词器（pg_jieba / zhparser 均未安装），
--   to_tsvector('simple', '太阳之为病，脉浮，头项强痛而恶寒') 会把连续汉字当成一个 token，
--   用 '头项强痛' 去 plainto_tsquery 查不到；因此不用 tsvector/GIN(tsvector)，
--   改用 pg_trgm（GIN + gin_trgm_ops）支撑 ilike 子串与 similarity，
--   中文任意子串可命中，且与 2026-11-14 个人记忆检索的选型保持一致。
--
-- 数据口径（源头 <data-dir>\records.json，13,112 条）：
--   sh_clause     398 条  = kind='原文' 的记录（no 形如 1.001 … 398.001）
--   sh_annotation 12,714  = 13,112 − 398，其中
--                            · 398 条 kind='词解'
--                            · 11,940 条各家注解（clause_no 指向对应条文）
--                            · 376 条来自《六经八纲-读懂金匮要略》讲座（no='399.0'，不属伤寒论条文，
--                              clause_no 置 NULL，kind='金匮'，只用于全文检索，不进条文详情）
--   sh_chapter    10 章   = 前端 apps/guoxue-web/src/lib/tcm/sh-chapters.ts 的既有 slug

create schema if not exists guoxue;

create extension if not exists pg_trgm;

-- 章节：id 用前端既有 slug（taiyang-shang … yinyang-yi），title 是中文篇名
create table if not exists guoxue.sh_chapter (
  id        text primary key,
  title     text        not null,
  order_idx integer     not null
);

-- 条文：一条只有一个主文本，song 是宋本对照（全量仅 766 条非空）
create table if not exists guoxue.sh_clause (
  no         text primary key,                                  -- 1.001 … 398.001
  chapter    text        not null references guoxue.sh_chapter(id),
  volume     integer,                                           -- 源数据无卷次，留空
  order_idx  integer     not null,                              -- 1 … 398，列表排序用
  kangping   text        not null default '',                   -- 康平本/主文本
  song       text        not null default '',                   -- 宋本对照
  created_at timestamptz not null default now()
);

-- 注解：clause_no 可空（金匮讲座 376 条无对应条文），其余按条文挂
create table if not exists guoxue.sh_annotation (
  id         bigserial primary key,
  clause_no  text references guoxue.sh_clause(no) on delete cascade,
  author     text        not null,                              -- 注解人 / 词解 / 金匮篇名
  book       text        not null default '',
  kind       text        not null default '',                   -- 注解 / 词解 / 金匮
  ver        text        not null default '',
  body       text        not null default '',
  created_at timestamptz not null default now()
);

create index if not exists sh_clause_chapter_order_idx
  on guoxue.sh_clause (chapter, order_idx);

create index if not exists sh_annotation_clause_idx
  on guoxue.sh_annotation (clause_no);

create index if not exists sh_annotation_author_idx
  on guoxue.sh_annotation (author);

-- 种子幂等的自然键：同一条文下同一 (作者, 书, 版本, 正文) 只留一条，
-- 重复跑种子走 on conflict do update，不会重复插。
create unique index if not exists sh_annotation_natural_uniq
  on guoxue.sh_annotation ((coalesce(clause_no, '')), author, book, ver, md5(body));

-- 全文检索索引：条文正文（康平本 + 宋本拼一起）与注解正文各一条 trigram GIN
create index if not exists sh_clause_text_trgm
  on guoxue.sh_clause using gin ((coalesce(kangping, '') || ' ' || coalesce(song, '')) gin_trgm_ops);

create index if not exists sh_annotation_body_trgm
  on guoxue.sh_annotation using gin (body gin_trgm_ops);

-- ── migrations/2026-11-15-todo-owner-link.sql ──
-- mem.todo：加 owner_type / owner_id / link 三个字段（草稿，未执行，待用户批红）
-- 迁移日期：2026-11-15
-- 归属：memory-mcp（mem 库）
-- 幂等：可重复执行；列/索引/约束已存在时跳过
-- 回滚：2026-11-15-todo-owner-link-rollback.sql
--
-- 设计要点（和「生产历史数据一行不删不改」对齐）：
--   1. 三列全部 **可空、不给默认值**，ADD COLUMN 是元数据操作，不重写表、不改任何历史行；
--   2. 历史行这三列保持 NULL，语义是「未知归属」。读侧一律 coalesce(owner_type,'human')，
--      要回填必须单独出数据迁移、单独批红，不在本脚本里做；
--   3. owner_id 不设外键：人侧是用户 id，agent 侧是 bot 名，两者不在同一张表；
--   4. link 用前缀约定而不是外键，指向别处的记录：
--        card:<卡片 id>        /  link:card:xxx
--        memorial:<奏折 id>    /  idea:<mem.idea.id>
--      前缀写错顶多跳转失败，不会破坏引用完整性，也不会级联删数据。
--
-- 为什么三列而不是一张关联表：
--   /growth/time 与 /court 是同一批待办的两个视角，一天要读几十次；
--   关联表会让每个列表页多一次 join，而归属只有一对一。等需要多对多再拆表。

alter table mem.todo add column if not exists owner_type text;
alter table mem.todo add column if not exists owner_id   text;
alter table mem.todo add column if not exists link       text;

-- 取值域约束（幂等：约束已存在就跳过）
do $$
begin
  if not exists (
    select 1 from pg_constraint
     where conname = 'todo_owner_type_chk'
       and conrelid = 'mem.todo'::regclass
  ) then
    alter table mem.todo
      add constraint todo_owner_type_chk
      check (owner_type is null or owner_type in ('human','agent'));
  end if;
end $$;

-- /growth/time：按人/代理 + 状态取待办（部分索引，null 的历史行不进索引）
create index if not exists todo_owner_idx
  on mem.todo (user_id, owner_type, status, due_at)
  where owner_type is not null;

-- /court：按 link 反查「这条待办挂在哪张卡/哪份奏折」
create index if not exists todo_link_idx
  on mem.todo (user_id, link)
  where link is not null and link <> '';

comment on column mem.todo.owner_type is 'human=用户本人；agent=某个 bot；NULL=历史行，读侧按 human 处理';
comment on column mem.todo.owner_id   is 'human 时是用户 id；agent 时是 bot 名（与 list_bots 逐字一致）';
comment on column mem.todo.link       is '前缀约定：card:<id> / memorial:<id> / idea:<id>，不设外键';

-- 读侧约定（不改表，写在代码里）：
--   /growth/time   select ... from mem.todo
--                  where user_id = $1 and coalesce(owner_type,'human') = 'human'
--   /growth/time   关联 agent 待办（只读展示）
--                  ... where user_id = $1 and owner_type = 'agent'
--   /court         ... where user_id = $1 and owner_type = 'agent';

-- ── migrations/2026-11-15-zhishu-ban.sql ──
-- 封号名单：正式版表结构（**脚本只交，未执行，等用户/总经理批红**）
-- 拟执行日期：待批
-- 归属：api（zhishu 库 public schema）
-- 幂等：create table/index if not exists，可重复执行
-- 回滚：见 2026-11-15-zhishu-ban-rollback.sql
--
-- 现状：今晚先走环境变量 BANNED_EMAILS / BANNED_USER_IDS（见 api/internal/httpapi/bans.go），
--       命中后登录 403、已登录的 /api/auth/session 与内部 gate 也 403。
-- 批红后把 bans.go 的 IsBanned 换成「环境变量 OR 查本表」，接口形状不用动。
--
-- 注意（需要批红时一起确认）：卡上定的是 email 做主键，那么「只按 user_id 封、
-- 不知道邮箱」的场景就得塞一个占位 email。如果要支持纯 user_id 封禁，
-- 建议改成 id bigserial 主键 + email/user_id 各一个 partial unique index。
-- 这里先按卡上的字段落地。

create table if not exists public.zhishu_ban (
  email     text primary key,
  user_id   text,
  reason    text        not null default '',
  banned_at timestamptz not null default now(),
  banned_by text        not null default ''
);

-- 按 user_id 反查封禁（只对填了 user_id 的行建，省空间）
create index if not exists zhishu_ban_user_idx
  on public.zhishu_ban (user_id)
  where user_id is not null;

-- ── migrations/2026-11-16-activity-log-end-nullable.sql ──
-- 计划块允许没有结束时间（growth.activity_log 约束放松）
-- 迁移日期：2026-11-16
-- 归属：智枢 zhishu 库 growth schema
-- 幂等：约束先 drop if exists 再 add、函数 create or replace、触发器 drop/create，重复执行不报错
-- 回滚：见 2026-11-16-activity-log-end-nullable-rollback.sql
--
-- 背景（内容副总 2026-11-16）：
--   原定义在 2026-11-15-activity-block.sql:64 `end_at timestamptz not null`、
--   :72 `check (end_at > start_at)`，导致「先排计划、收工后补时长」写不进去。
--   现在：计划块只记 start_at（end_at 为 null），收工后再补 end_at。
--
-- 口径：
--   1. end_at 可空；跨度约束改成 `end_at is null or end_at > start_at`（相等仍拒）。
--   2. status='实做' 必须有 end_at —— 用触发器给中文报错文案（CHECK 的报错不可定制）。
--   3. status 枚举保持库内中文值 ('计划','实做','未记')，不引入 planned/actual 之类英文值。
--   4. duration_min 是生成列：end_at 为空时它自然为 null（不是 0），不用改列定义。

-- ⚠ 序列空洞说明（2026-11-16 核过）：本表 id 存在 13–28 的空洞，那是「插入被拒 / 事务回滚」
--   消耗掉的序列值（nextval 不随事务回滚），**不是数据缺失，勿清理、勿重排序列**。
--   详见同目录 README.md 的「id 空洞」一节。
alter table growth.activity_log alter column end_at drop not null;

-- 跨度：有结束时间才比大小；没有结束时间的计划块不参与比较。
alter table growth.activity_log drop constraint if exists activity_log_span;
alter table growth.activity_log
  add constraint activity_log_span check (end_at is null or end_at > start_at);

-- 实做块必须有 end_at；报错文案统一成这句（不要写「必填」）。
create or replace function growth.activity_log_require_end() returns trigger
language plpgsql as $$
begin
  if new.status = '实做' and new.end_at is null then
    raise exception '计划块可以没有结束时间；收工后补 end_at'
      using errcode = 'check_violation',
            hint = 'status=实做 的时间块必须填 end_at；只有 status=计划 的块可以先没有结束时间';
  end if;
  return new;
end $$;

comment on function growth.activity_log_require_end() is
  '实做块必须带 end_at；计划块允许 end_at 为空（2026-11-16）。';

drop trigger if exists activity_log_require_end on growth.activity_log;
create trigger activity_log_require_end
  before insert or update on growth.activity_log
  for each row execute function growth.activity_log_require_end();

comment on column growth.activity_log.end_at is
  '结束时间：计划块可为空（收工后补）；status=实做 时必须非空，由 activity_log_require_end 触发器强制。';

-- ── migrations/2026-11-16-ai-call-media.sql ──
-- ai.call 媒体类扩列（图片/视频也能记账）
-- 状态：**已执行** —— 用户 2026-11-16 批红，智枢后端执行；
--       执行记录（含回填与修正）见 docs/org/tech/ai-call-media-backfill.md 第八节。
--       本文件是那次执行的原样 DDL 原文，改它等于改历史，别改。
-- 迁移日期：2026-11-16
-- 归属：智枢 zhishu 库 ai schema（表 ai.call）
-- 幂等：全部 `add column if not exists`，可重复执行；`comment on column` 本身幂等
-- 回滚：见 2026-11-16-ai-call-media-rollback.sql
--
-- 改了什么（9 列，全部可空，不动既有数据）：
--   workflow / prompt_text / seed / width / height / frames / peak_vram_mib / output_path / meta
--
-- 为什么：
--   用户要求「生成的图片和视频也记进同一个账本，不另开表」，要能回答
--   这次生成用了什么工作流、什么 prompt、什么参数、多久、多大、产物在哪。
--   现有 ai.call 只够记文本调用（tokens / latency / gpu_seconds / ok / error_code），
--   媒体必需的工作流名、prompt 原文、seed、宽高帧数、显存峰值、产物路径都没有落点。
--
-- 复用既有列（不加新列，避免同义列分叉）：
--   任务类型  → task            （image / video / text；已存在，别再造 kind）
--   耗时      → latency_ms + gpu_seconds（已存在）
--   成败/错误 → ok + error_code （已存在）
--   模型      → endpoint_id 关联 ai.endpoint，需要时 join 取（别加 model_code）
--
-- 隐私口径（2026-11-16 定，本次不变）：
--   文字类（task=text）：仍然只存 prompt_hash（64 位 sha256）+ prompt_head 前 50 字，**不存原文**；
--   媒体类（task=image/video）才写 prompt_text 原文 —— 出图/出片的重跑、复现、争议排查离不了原文，
--   而文本对话的隐私成本完全是另一回事。本列注释里写死这条，别让后来人"顺手"打开。
--
-- 其它参数（steps / cfg / sampler / scheduler / 模型文件名 / 放大倍率 / 环境快照 hash）
-- 一律进 meta jsonb，不加碎列；读的时候 `coalesce(meta,'{}'::jsonb)`。
--
-- 现场事实（2026-11-16 20:5x 只读核对）：
--   ai.call 共 15 列、3 行（task = smoke / smoke2 / smoke2，全部 16:39–16:43 的冒烟数据），
--   没有任何真实调用，也没有 jsonb 列 —— 现在扩列代价为零，不会碰到真实数据。
--   既有索引 4 个：call_pkey(id)、call_time_idx(created_at desc)、
--   call_user_time_idx(user_id, created_at desc)、call_endpoint_time_idx(endpoint_id, created_at desc)。
--
-- 本次**不加索引**：按「只加可空列」的口径，索引留到有按 task 列表查询的真实需求再加
-- （候选：`create index concurrently ... on ai.call (task, created_at desc) where task in ('image','video')`）。


alter table ai.call add column if not exists workflow      text;
alter table ai.call add column if not exists prompt_text   text;
alter table ai.call add column if not exists seed          bigint;
alter table ai.call add column if not exists width         integer;
alter table ai.call add column if not exists height        integer;
alter table ai.call add column if not exists frames        integer;
alter table ai.call add column if not exists peak_vram_mib integer;
alter table ai.call add column if not exists output_path   text;
alter table ai.call add column if not exists meta          jsonb;

comment on column ai.call.task is
  '任务类型：text（文本对话，历史默认）/ image（出图）/ video（出片）。历史行里有 smoke、smoke2 冒烟值，故不加 CHECK 约束。';
comment on column ai.call.workflow is
  '工作流名（出图/出片用的 API JSON 文件名或分支名，如 xxx.api.json）。文本类为空。';
comment on column ai.call.prompt_text is
  '⚠ 仅媒体类（task in image,video）记录 prompt 原文；文字类只存 prompt_hash + prompt_head 前 50 字，禁止写本列（2026-11-16 隐私口径）。';
comment on column ai.call.seed is
  '生成种子。ComfyUI 的 64 位无符号种子超过 bigint 上限时置空，原值放 meta.seed_raw。';
comment on column ai.call.width is '产物宽度（像素）。文本类为空。';
comment on column ai.call.height is '产物高度（像素）。文本类为空。';
comment on column ai.call.frames is
  '视频帧数。图片为 1 或空；拿不到真实帧数时留空，不猜。';
comment on column ai.call.peak_vram_mib is
  '生成过程显存峰值（MiB）。只记实测值，采不到就留空，不填估算。';
comment on column ai.call.output_path is
  '产物路径（服务端本地绝对路径或对象存储 key）。图片=单文件；视频=成片。多产物时首个在此，全部列表放 meta.outputs。';
comment on column ai.call.meta is
  '其它参数（steps/cfg/sampler/scheduler/模型文件名/放大倍率/环境快照 hash/产物列表等）。不加碎列，读时 coalesce(meta,''{}''::jsonb)。';


-- 执行后自检（只读）：
--   select column_name, data_type, is_nullable from information_schema.columns
--    where table_schema='ai' and table_name='call' order by ordinal_position;   -- 期望 24 列
--   select count(*) from ai.call;                                              -- 期望仍是 3（加列不改行）
--   select count(*) from ai.call where task in ('image','video');               -- 期望 0（尚无媒体行）;

-- ── migrations/2026-11-16-forgot-password.sql ──
-- 忘记密码（2026-11-16）：邮箱验证码改密
-- 1) 验证码表加 purpose（login|reset 必须分开，登录码不能换改密）
-- 2) 新建 public.web_credential：智枢侧的密码覆盖值（bcrypt 哈希），不写老库 mz_user
-- 幂等；回滚见同名 -rollback 说明（删列 / 删表）。

alter table if exists x_observe_email_code
  add column if not exists purpose text not null default 'login';

do $$
begin
  if not exists (
    select 1 from pg_constraint where conname = 'x_observe_email_code_purpose_chk'
  ) then
    alter table x_observe_email_code
      add constraint x_observe_email_code_purpose_chk check (purpose in ('login', 'reset'));
  end if;
end $$;

create table if not exists public.web_credential (
  user_ref      text primary key,
  email         text not null,
  password_hash text not null,
  updated_at    timestamptz not null default now()
);

create index if not exists web_credential_email_idx on public.web_credential (lower(email));

comment on table public.web_credential is
  '智枢侧密码覆盖值（bcrypt）。存在则密码登录只认它，老站 mz_user 不受影响；删行即恢复老密码。';

-- ── migrations/2026-11-16-growth-bill.sql ──
-- 账单表 growth.bill（用户 2026-11-16 批红）
-- 迁移日期：2026-11-16
-- 归属：智枢 zhishu 库 growth schema
-- 幂等：表/索引 if not exists，可重复执行
-- 回滚：见 2026-11-16-growth-bill-rollback.sql
--
-- 依据 docs/org/tech/bills-migration-plan.md：只新增 1 张表，分类/账户都不建表
-- （分类走文本快照、账户只存显示名，payment/account 敏感字段一律不迁）。
-- 导入工具：api/cmd/billsimport（source='legacy_pim_bill'，幂等键 user_id+legacy_id）。

create table if not exists growth.bill (
  id              bigserial primary key,
  user_id         text not null,
  legacy_id       text,
  title           text not null,
  amount          numeric(12,2) not null check (amount >= 0),
  currency        char(3) not null default 'CNY',
  kind            text not null check (kind in ('income','expense','transfer')),
  category_key    text,
  category_title  text,
  category_mapped boolean not null default true,
  account_label   text,
  occurred_at     timestamptz not null,
  note            text,
  source          text not null default 'manual',
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now(),
  constraint bill_user_legacy_uk unique (user_id, legacy_id)
);

create index if not exists bill_user_time_idx on growth.bill (user_id, occurred_at desc);
create index if not exists bill_user_kind_idx on growth.bill (user_id, kind);

comment on table growth.bill is
  '账单事件（金额）。老站 pim_bill 迁入，source=legacy_pim_bill；分类/账户不建表，只存文本快照。';
comment on column growth.bill.legacy_id is '老库 pim_bill.id，导入幂等键（配 user_id 唯一）。';
comment on column growth.bill.category_mapped is
  'false = 老分类对不上分类表（英文枚举等），页面标「未归类」，标题照抄原文不翻译。';

-- ── migrations/2026-11-16-page-rule-reconcile.sql ──
-- page_rule 对账（2026-11-16）：停用死路径 + 补齐当前站真实路由
-- 真实路由 203 条；表内 745 条；死路径 565；缺失 58

-- 1) 死路径：标停用，不删
update public.page_rule set is_active = false, updated_at = now()
where (site, url) in (values ('guoxue','/gx'),('guoxue','/gx/dx/yi'),('guoxue','/tcm/diagnosis'),('guoxue','/tcm/diagnosis/bianzheng'),('guoxue','/tcm/diagnosis/comprehensive'),('guoxue','/tcm/diagnosis/pulse'),('guoxue','/tcm/diagnosis/tongue'),('guoxue','/tcm/diet'),('guoxue','/tcm/health/exercise'),('guoxue','/tcm/health/js'),('guoxue','/tcm/recipes'),('guoxue','/tcm/recipes/[id]'),('guoxue','/tcm/recipes/edit/[id]'),('wealth','/growth/affair'),('wealth','/growth/asset-20'),('wealth','/growth/champion-strategy'),('wealth','/growth/choose'),('wealth','/growth/choose/10-10-10'),('wealth','/growth/choose/5w2h'),('wealth','/growth/choose/ai-ml'),('wealth','/growth/choose/brainstorming'),('wealth','/growth/choose/cba'),('wealth','/growth/choose/decision-matrix'),('wealth','/growth/choose/decision-tree'),('wealth','/growth/choose/delphi'),('wealth','/growth/choose/mckinsey-7s'),('wealth','/growth/choose/mece'),('wealth','/growth/choose/pareto'),('wealth','/growth/choose/second-order'),('wealth','/growth/choose/six-hats'),('wealth','/growth/choose/statistical-theory'),('wealth','/growth/choose/swot'),('wealth','/growth/cognitive-gap'),('wealth','/growth/criticalChoices'),('wealth','/growth/criticalChoices/learning/[choiceId]'),('wealth','/growth/dfsqs'),('wealth','/growth/enlightenment'),('wealth','/growth/enlightenment/test'),('wealth','/growth/enlightenment/test/[levelId]'),('wealth','/growth/expression'),('wealth','/growth/human-nature'),('wealth','/growth/human-nature/analysis'),('wealth','/growth/human-nature/assessment'),('wealth','/growth/human-nature/basics'),('wealth','/growth/human-nature/ei'),('wealth','/growth/human-nature/ethics'),('wealth','/growth/human-nature/motivation'),('wealth','/growth/human-nature/patterns'),('wealth','/growth/human-nature/relationships'),('wealth','/growth/human-nature/social'),('wealth','/growth/infodiet'),('wealth','/growth/learning-acceleration'),('wealth','/growth/liaofan'),('wealth','/growth/liaofan/diary/[id]'),('wealth','/growth/liaofan/method/[id]'),('wealth','/growth/liaofan/review/[id]'),('wealth','/growth/mentor-luck'),('wealth','/growth/metacognition'),('wealth','/growth/microHabits'),('wealth','/growth/model'),('wealth','/growth/model/bayes'),('wealth','/growth/model/communication'),('wealth','/growth/model/creativity'),('wealth','/growth/model/decision'),('wealth','/growth/model/decision-tree'),('wealth','/growth/model/decision/six-decision-model'),('wealth','/growth/model/emotional'),('wealth','/growth/model/empathy'),('wealth','/growth/model/execution'),('wealth','/growth/model/execution/buffett-checklist'),('wealth','/growth/model/execution/checklist-management'),('wealth','/growth/model/execution/eisenhower-matrix'),('wealth','/growth/model/execution/goal-tree-method'),('wealth','/growth/model/execution/pomodoro-technique'),('wealth','/growth/model/execution/quadrant-time-management'),('wealth','/growth/model/execution/smart-goals'),('wealth','/growth/model/execution/wbs-structure'),('wealth','/growth/model/execution/woop-model'),('wealth','/growth/model/firstThink'),('wealth','/growth/model/goal'),('wealth','/growth/model/goal/5w2h-analysis'),('wealth','/growth/model/goal/countdown-model'),('wealth','/growth/model/goal/ogsma-management'),('wealth','/growth/model/goal/okr-management'),('wealth','/growth/model/goal/pdca-cycle'),('wealth','/growth/model/goal/priority-matrix'),('wealth','/growth/model/goal/scoring-evaluation'),('wealth','/growth/model/goal/smart-goals'),('wealth','/growth/model/goal/swot-analysis'),('wealth','/growth/model/integration'),('wealth','/growth/model/leadership'),('wealth','/growth/model/marketing'),('wealth','/growth/model/minimax'),('wealth','/growth/model/ooda-cycle'),('wealth','/growth/model/planning'),('wealth','/growth/model/progress'),('wealth','/growth/model/recognition'),('wealth','/growth/model/review'),('wealth','/growth/model/storytelling'),('wealth','/growth/model/study'),('wealth','/growth/model/study/active-recall'),('wealth','/growth/model/study/deliberate-practice'),('wealth','/growth/model/study/feynman-technique'),('wealth','/growth/model/study/knowledge-graph'),('wealth','/growth/model/study/learning-pyramid'),('wealth','/growth/model/study/link'),('wealth','/growth/model/study/spaced-repetition'),('wealth','/growth/model/think'),('wealth','/growth/model/think/first-principles'),('wealth','/growth/model/thinking'),('wealth','/growth/model/time-matrix'),('wealth','/growth/model/wealth'),('wealth','/growth/model/wealth/business-map'),('wealth','/growth/model/wealth/capital-model'),('wealth','/growth/model/wealth/class-mobility-model'),('wealth','/growth/model/wealth/compound-thinking-model'),('wealth','/growth/model/wealth/resource-inventory-model'),('wealth','/growth/model/wealth/wealth-accumulation-model'),('wealth','/growth/model/wealth/wealth-funnel-model'),('wealth','/growth/networking-masters'),('wealth','/growth/path'),('wealth','/growth/personal-brand'),('wealth','/growth/plans'),('wealth','/growth/principles'),('wealth','/growth/principles/decision'),('wealth','/growth/principles/growth'),('wealth','/growth/principles/life'),('wealth','/growth/principles/work'),('wealth','/growth/qs'),('wealth','/growth/record'),('wealth','/growth/self'),('wealth','/growth/state-optimization'),('wealth','/growth/team-building'),('wealth','/growth/time-value'),('wealth','/growth/video-marketing'),('wealth','/growth/video-marketing/account-setup'),('wealth','/growth/video-marketing/business-positioning'),('wealth','/growth/video-marketing/categories/[categoryId]'),('wealth','/growth/video-marketing/content-positioning'),('wealth','/growth/video-marketing/differentiation-planning'),('wealth','/growth/video-marketing/steps/[stepId]'),('wealth','/growth/video-marketing/strategies/[id]'),('wealth','/growth/viewpoint'),('wealth','/growth/write'),('wealth','/growth/xmt'),('wealth','/growth/xmt/db'),('wealth','/growth/xmt/dw'),('wealth','/growth/xmt/pt'),('wealth','/growth/xmt/pt/[platform]'),('wealth','/growth/xmt/sd'),('wealth','/growth/xmt/xhs'),('wealth','/growth/xmt/zh'),('wealth','/growth/yxfz'),('wealth','/growth/yxfz/antifragile'),('wealth','/growth/yxfz/attraction'),('wealth','/growth/yxfz/black-swan'),('wealth','/growth/yxfz/broken-window'),('wealth','/growth/yxfz/causality'),('wealth','/growth/yxfz/chaos-order'),('wealth','/growth/yxfz/compound-effect'),('wealth','/growth/yxfz/energy-conservation'),('wealth','/growth/yxfz/entropy'),('wealth','/growth/yxfz/inspired-action'),('wealth','/growth/yxfz/jungle-law'),('wealth','/growth/yxfz/oneness'),('wealth','/growth/yxfz/opportunity-cost'),('wealth','/growth/yxfz/pareto-principle'),('wealth','/growth/yxfz/periodicity'),('wealth','/growth/yxfz/quality-quantity'),('wealth','/growth/yxfz/survivor-bias'),('wealth','/growth/yxfz/vibration'),('wealth','/growth/yxfz/willpower'),('wealth','/growth/yxfz/yin-yang'),('wealth','/learn/[subject]'),('wealth','/learn/[subject]/[stage]'),('wealth','/learn/knowledge'),('wealth','/learn/lessons'),('wealth','/learn/path/[routeId]'),('wealth','/learn/progress'),('wealth','/learn/record/[logId]'),('wealth','/learn/records'),('wealth','/learn/routes'),('wealth','/learn/session/[lessonId]'),('wealth','/learn/session/[lessonId]/result'),('wealth','/learn/wrong'),('zhishu','/about'),('zhishu','/admin/ai/knowledge'),('zhishu','/admin/ai/knowledge-chat'),('zhishu','/admin/ai/knowledge-doc'),('zhishu','/admin/ai/knowledge/[id]'),('zhishu','/admin/ai/log'),('zhishu','/admin/ai/model'),('zhishu','/admin/ai/task'),('zhishu','/admin/ai/vector'),('zhishu','/admin/ai/vector/sync'),('zhishu','/admin/chat'),('zhishu','/admin/class'),('zhishu','/admin/cms/link'),('zhishu','/admin/comment'),('zhishu','/admin/contribute'),('zhishu','/admin/dict'),('zhishu','/admin/dict/[code]'),('zhishu','/admin/far'),('zhishu','/admin/files'),('zhishu','/admin/files/oss'),('zhishu','/admin/fortune/indicator-data'),('zhishu','/admin/fortune/opinion'),('zhishu','/admin/log'),('zhishu','/admin/page'),('zhishu','/admin/search'),('zhishu','/admin/system'),('zhishu','/admin/task'),('zhishu','/admin/tg'),('zhishu','/admin/tickflow'),('zhishu','/admin/user'),('zhishu','/admin/word'),('zhishu','/ai'),('zhishu','/ai/algorithms'),('zhishu','/ai/algorithms/basics'),('zhishu','/ai/algorithms/deep-learning'),('zhishu','/ai/algorithms/dqn'),('zhishu','/ai/algorithms/machine-learning'),('zhishu','/ai/algorithms/nlp'),('zhishu','/ai/algorithms/policy-gradient'),('zhishu','/ai/algorithms/reinforcement-learning'),('zhishu','/ai/cases'),('zhishu','/ai/chat'),('zhishu','/ai/core'),('zhishu','/ai/core/agent'),('zhishu','/ai/core/embedding'),('zhishu','/ai/core/fine-tuning'),('zhishu','/ai/core/function-calling'),('zhishu','/ai/core/rag'),('zhishu','/ai/deploy'),('zhishu','/ai/gpu'),('zhishu','/ai/hardware'),('zhishu','/ai/models'),('zhishu','/ai/prompt/[id]'),('zhishu','/ai/prompts'),('zhishu','/ai/quantization'),('zhishu','/ai/skill'),('zhishu','/ai/skill/[id]'),('zhishu','/ai/study/prompt'),('zhishu','/ai/tsc'),('zhishu','/article/[id]'),('zhishu','/article/edit/[id]'),('zhishu','/articles'),('zhishu','/bbs'),('zhishu','/bbs/forums/[id]'),('zhishu','/bbs/threads/[id]'),('zhishu','/black-room'),('zhishu','/business'),('zhishu','/business/fx/jp'),('zhishu','/business/fx/sc'),('zhishu','/business/jyfx'),('zhishu','/business/xq'),('zhishu','/changelog'),('zhishu','/chat'),('zhishu','/chat/[id]'),('zhishu','/cms/album/edit/[id]'),('zhishu','/cms/book/edit/[id]'),('zhishu','/cms/bookList/edit/[id]'),('zhishu','/cms/code/edit/[id]'),('zhishu','/cms/course/edit/[id]'),('zhishu','/cms/image/edit/[id]'),('zhishu','/cms/interview/[id]/edit'),('zhishu','/cms/interview/knowledge/[id]'),('zhishu','/cms/interview/module/[id]'),('zhishu','/cms/interview/position/[id]'),('zhishu','/cms/link/edit/[id]'),('zhishu','/cms/people/edit/[id]'),('zhishu','/cms/question/[id]/practice'),('zhishu','/cms/question/edit/[id]'),('zhishu','/cms/sentence/edit/[id]'),('zhishu','/cms/soft/edit/[id]'),('zhishu','/cms/speech/edit/[id]'),('zhishu','/compare'),('zhishu','/compare/[id]'),('zhishu','/compare/album/[id]'),('zhishu','/compare/product/[id]'),('zhishu','/compare/table/[id]'),('zhishu','/compare/table/[id]/edit'),('zhishu','/contact'),('zhishu','/content/[id]'),('zhishu','/fortune'),('zhishu','/fortune/assets-liabilities'),('zhishu','/fortune/deflation-coping'),('zhishu','/fortune/etf-ranking'),('zhishu','/fortune/index/[code]'),('zhishu','/fortune/passive-income'),('zhishu','/fortune/prediction'),('zhishu','/fortune/prediction/ndx'),('zhishu','/fortune/risk'),('zhishu','/fortune/stock/[code]'),('zhishu','/fortune/study/decision-model'),('zhishu','/fortune/study/drawdown-management'),('zhishu','/fortune/study/execution'),('zhishu','/fortune/study/external-factors'),('zhishu','/fortune/study/family-office'),('zhishu','/fortune/study/interest-misalignment'),('zhishu','/fortune/study/macro-superstition'),('zhishu','/fortune/study/overconfidence'),('zhishu','/fortune/study/position-management'),('zhishu','/fortune/study/private-fund'),('zhishu','/fortune/study/reits'),('zhishu','/fortune/study/risk-essence'),('zhishu','/fortune/study/timing-trap'),('zhishu','/fortune/study/trust-planning'),('zhishu','/fortune/tutorial/top-bottom-structure'),('zhishu','/graph'),('zhishu','/group'),('zhishu','/groupChat'),('zhishu','/howToAsk'),('zhishu','/message'),('zhishu','/message/[id]'),('zhishu','/mf'),('zhishu','/page'),('zhishu','/pick'),('zhishu','/pick/brands'),('zhishu','/pick/categories'),('zhishu','/pick/computer'),('zhishu','/pick/lcd'),('zhishu','/pick/parameters'),('zhishu','/pick/product-parameter-values'),('zhishu','/pick/product/[id]'),('zhishu','/pick/products'),('zhishu','/pim'),('zhishu','/pim/accounts'),('zhishu','/pim/affair'),('zhishu','/pim/ask'),('zhishu','/pim/bills'),('zhishu','/pim/choose'),('zhishu','/pim/choose/[id]'),('zhishu','/pim/choose/critical-choices'),('zhishu','/pim/choose/critical-choices/[id]'),('zhishu','/pim/events'),('zhishu','/pim/events/[id]'),('zhishu','/pim/goods'),('zhishu','/pim/goods/[id]/edit'),('zhishu','/pim/goods/new'),('zhishu','/pim/habit'),('zhishu','/pim/habit-checkin'),('zhishu','/pim/habit/[id]'),('zhishu','/pim/model'),('zhishu','/pim/model/[id]'),('zhishu','/pim/model/enlightenment'),('zhishu','/pim/model/enlightenment/test'),('zhishu','/pim/model/enlightenment/test/[levelId]'),('zhishu','/pim/model/metacognition'),('zhishu','/pim/plans'),('zhishu','/pim/principles'),('zhishu','/pim/principles/[id]'),('zhishu','/pim/record'),('zhishu','/pim/sop'),('zhishu','/pim/sop/[id]'),('zhishu','/pim/sop/[id]/edit'),('zhishu','/pim/sop/new'),('zhishu','/pim/time-value'),('zhishu','/pim/zstx'),('zhishu','/privacy'),('zhishu','/resource/[id]'),('zhishu','/resource/edit/[id]'),('zhishu','/resources'),('zhishu','/shop/goods'),('zhishu','/shop/goods/[id]'),('zhishu','/term'),('zhishu','/term/[id]'),('zhishu','/term/quiz'),('zhishu','/terms'),('zhishu','/test/rich-text'),('zhishu','/trading'),('zhishu','/trading/asset-allocation'),('zhishu','/trading/assetRanking'),('zhishu','/trading/backtest'),('zhishu','/trading/buy-timing'),('zhishu','/trading/community'),('zhishu','/trading/dashboard'),('zhishu','/trading/emotion'),('zhishu','/trading/etf'),('zhishu','/trading/etf-ranking'),('zhishu','/trading/etf/[code]'),('zhishu','/trading/etf/[code]/[indicator]'),('zhishu','/trading/etf/[code]/strategy/[indicator]'),('zhishu','/trading/etf/analysis/[etfCode]/[type]/[id]'),('zhishu','/trading/etf/chanlun/[etfCode]'),('zhishu','/trading/etf/compare'),('zhishu','/trading/etf/compare/[id]'),('zhishu','/trading/etf/edit/[code]'),('zhishu','/trading/etf/signal-filter'),('zhishu','/trading/etf/signal-rule/[etfCode]/[ruleCode]'),('zhishu','/trading/etf/strategy/[etfCode]'),('zhishu','/trading/etf/test/[code]'),('zhishu','/trading/etf/v2/[code]'),('zhishu','/trading/fund'),('zhishu','/trading/fund/[code]'),('zhishu','/trading/index/[code]'),('zhishu','/trading/indicator'),('zhishu','/trading/indicator/[id]'),('zhishu','/trading/indicator/edit/[id]'),('zhishu','/trading/investment'),('zhishu','/trading/investment/etf'),('zhishu','/trading/investment/etf/[id]'),('zhishu','/trading/investment/etf/[id]/indicator'),('zhishu','/trading/investment/fund'),('zhishu','/trading/investment/fund/[id]'),('zhishu','/trading/investment/fund/edit/[id]'),('zhishu','/trading/investment/index'),('zhishu','/trading/investment/index/[id]'),('zhishu','/trading/investment/stock'),('zhishu','/trading/investment/stock/[id]'),('zhishu','/trading/investment/stock/edit/[id]'),('zhishu','/trading/journal'),('zhishu','/trading/learn'),('zhishu','/trading/learn/allocation'),('zhishu','/trading/learn/assets'),('zhishu','/trading/learn/cash'),('zhishu','/trading/learn/compound'),('zhishu','/trading/learn/deflation'),('zhishu','/trading/learn/diversification'),('zhishu','/trading/learn/economiccycle'),('zhishu','/trading/learn/final'),('zhishu','/trading/learn/funds'),('zhishu','/trading/learn/income'),('zhishu','/trading/learn/index'),('zhishu','/trading/learn/insurance'),('zhishu','/trading/learn/investment-tools'),('zhishu','/trading/learn/market-rules'),('zhishu','/trading/learn/mindset'),('zhishu','/trading/learn/money'),('zhishu','/trading/learn/planning'),('zhishu','/trading/learn/portfolio'),('zhishu','/trading/learn/portfolio-building'),('zhishu','/trading/learn/pyramid'),('zhishu','/trading/learn/self-awareness'),('zhishu','/trading/learn/strategy'),('zhishu','/trading/learn/why'),('zhishu','/trading/levels'),('zhishu','/trading/manage/portfolio'),('zhishu','/trading/manage/portfolio/[id]'),('zhishu','/trading/manage/portfolio/edit/[id]'),('zhishu','/trading/manage/portfolio/square'),('zhishu','/trading/manage/position'),('zhishu','/trading/manage/position/[id]'),('zhishu','/trading/manage/position/institution/[id]'),('zhishu','/trading/manage/position/master/[id]'),('zhishu','/trading/manage/position/my'),('zhishu','/trading/manage/position/user/[id]'),('zhishu','/trading/manage/position/user/me'),('zhishu','/trading/manage/strategy'),('zhishu','/trading/manage/strategy/[code]'),('zhishu','/trading/manage/strategy/edit/[id]'),('zhishu','/trading/opinion'),('zhishu','/trading/opinion/[id]'),('zhishu','/trading/opinion/edit/[id]'),('zhishu','/trading/portfolio'),('zhishu','/trading/prediction'),('zhishu','/trading/prediction/ndx'),('zhishu','/trading/risk'),('zhishu','/trading/rules/assets-buy'),('zhishu','/trading/rules/discipline'),('zhishu','/trading/rules/how-much'),('zhishu','/trading/rules/where-to-buy'),('zhishu','/trading/sell-timing'),('zhishu','/trading/simulator'),('zhishu','/trading/stock/[code]'),('zhishu','/trading/strategy'),('zhishu','/trading/study/decision-model'),('zhishu','/trading/study/drawdown-management'),('zhishu','/trading/study/execution'),('zhishu','/trading/study/external-factors'),('zhishu','/trading/study/family-office'),('zhishu','/trading/study/fk'),('zhishu','/trading/study/index'),('zhishu','/trading/study/interest-misalignment'),('zhishu','/trading/study/lossMoney'),('zhishu','/trading/study/lossMoney/[slug]'),('zhishu','/trading/study/lossMoney/life-time-line'),('zhishu','/trading/study/lossMoney/risk-assessment'),('zhishu','/trading/study/lossMoney/story-library'),('zhishu','/trading/study/macro-superstition'),('zhishu','/trading/study/overconfidence'),('zhishu','/trading/study/path'),('zhishu','/trading/study/path/kelly'),('zhishu','/trading/study/poorRich'),('zhishu','/trading/study/position-management'),('zhishu','/trading/study/private-fund'),('zhishu','/trading/study/property'),('zhishu','/trading/study/property/a-stocks'),('zhishu','/trading/study/property/asset-liability'),('zhishu','/trading/study/property/asset-overview'),('zhishu','/trading/study/property/bitcoin'),('zhishu','/trading/study/property/crude-oil'),('zhishu','/trading/study/property/dollar-fund'),('zhishu','/trading/study/property/gold'),('zhishu','/trading/study/property/gold/channels'),('zhishu','/trading/study/property/gold/history'),('zhishu','/trading/study/property/gold/quiz'),('zhishu','/trading/study/property/gold/resources'),('zhishu','/trading/study/property/gold/supply-demand'),('zhishu','/trading/study/property/gold/timing'),('zhishu','/trading/study/property/hk-dividend'),('zhishu','/trading/study/property/interactive-quiz'),('zhishu','/trading/study/property/liability-list'),('zhishu','/trading/study/property/nasdaq'),('zhishu','/trading/study/property/nikkei'),('zhishu','/trading/study/property/quality-standards'),('zhishu','/trading/study/property/recommendation-generator'),('zhishu','/trading/study/property/us-stocks'),('zhishu','/trading/study/reits'),('zhishu','/trading/study/risk-essence'),('zhishu','/trading/study/safety-margin'),('zhishu','/trading/study/sp'),('zhishu','/trading/study/trust-planning'),('zhishu','/trading/study/vipPath'),('zhishu','/trading/study/vipPath/advance'),('zhishu','/trading/study/vipPath/develop'),('zhishu','/trading/study/vipPath/master'),('zhishu','/trading/study/vipPath/novice'),('zhishu','/trading/study/vipPath/stabilize'),('zhishu','/trading/system'),('zhishu','/trading/system/div'),('zhishu','/trading/system/tech'),('zhishu','/trading/system/tech/bollinger'),('zhishu','/trading/system/tech/cci'),('zhishu','/trading/system/tech/chart-patterns'),('zhishu','/trading/system/tech/chip'),('zhishu','/trading/system/tech/ema'),('zhishu','/trading/system/tech/kdj'),('zhishu','/trading/system/tech/kline'),('zhishu','/trading/system/tech/macd'),('zhishu','/trading/system/tech/macd/test'),('zhishu','/trading/system/tech/rsi'),('zhishu','/trading/system/tech/volume'),('zhishu','/trading/tool/decision'),('zhishu','/trading/tool/income-assessment'),('zhishu','/trading/tool/position-management'),('zhishu','/trading/tool/position-management/equal-amount'),('zhishu','/trading/tool/position-management/fixed-ratio'),('zhishu','/trading/tool/position-management/funnel'),('zhishu','/trading/tool/position-management/inverted-pyramid'),('zhishu','/trading/tool/position-management/kelly-formula'),('zhishu','/trading/tool/position-management/pyramid'),('zhishu','/trading/tool/risk-assessment'),('zhishu','/trading/tool/rr'),('zhishu','/trading/tool/salary-plan'),('zhishu','/trading/tool/trade-plans'),('zhishu','/trading/tool/trade-plans/[id]'),('zhishu','/trading/tool/trade-plans/[id]/edit'),('zhishu','/trading/tool/trade-plans/new'),('zhishu','/trading/tool/trade-plans/public'),('zhishu','/trading/tool/wealth-assessment'),('zhishu','/trading/tutorial/top-bottom-structure'),('zhishu','/trading/watchlist'),('zhishu','/user/ai/model'),('zhishu','/user/ai/provider'),('zhishu','/user/contribute'),('zhishu','/user/invite'),('zhishu','/user/log'),('zhishu','/user/login'),('zhishu','/user/profile'),('zhishu','/user/register'),('zhishu','/user/share'),('zhishu','/vip'),('zhishu','/vip/money'),('zhishu','/vipte'));

-- 2) 缺失路由：补规则（内容页 public / 个人页 login / 后台 admin）
insert into public.page_rule (site, url, permission_type, is_active, title, page_kind) values
  ('zhishu','/admin/coord','admin',true,'','static'),
  ('zhishu','/admin/coord/conv','admin',true,'','static'),
  ('zhishu','/admin/coord/ideas','admin',true,'','static'),
  ('zhishu','/admin/wssb','admin',true,'','static'),
  ('zhishu','/cards','login',true,'','static'),
  ('zhishu','/cms/article','public',true,'','static'),
  ('zhishu','/cms/article/[id]','public',true,'','static'),
  ('zhishu','/cms/compare','public',true,'','static'),
  ('zhishu','/cms/compare/[id]','public',true,'','static'),
  ('zhishu','/cms/compare/[id]/board/[specId]','public',true,'','static'),
  ('zhishu','/cms/compare/album/[id]','public',true,'','static'),
  ('zhishu','/cms/compare/product/[id]','public',true,'','static'),
  ('zhishu','/cms/prompts','public',true,'','static'),
  ('zhishu','/cms/queue','login',true,'','static'),
  ('zhishu','/cms/resource','public',true,'','static'),
  ('zhishu','/cms/resource/[id]','public',true,'','static'),
  ('zhishu','/cms/resource/[id]/edit','login',true,'','static'),
  ('zhishu','/compose','login',true,'','static'),
  ('zhishu','/court','login',true,'','static'),
  ('zhishu','/items','public',true,'','static'),
  ('zhishu','/items/[id]','public',true,'','static'),
  ('zhishu','/login','public',true,'','static'),
  ('zhishu','/outputs','login',true,'','static'),
  ('zhishu','/outputs/[id]','login',true,'','static'),
  ('zhishu','/plugin','login',true,'','static'),
  ('zhishu','/review','login',true,'','static'),
  ('zhishu','/scenes','public',true,'','static'),
  ('zhishu','/scenes/[code]','public',true,'','static'),
  ('zhishu','/sources','login',true,'','static'),
  ('zhishu','/topics','login',true,'','static'),
  ('zhishu','/topics/[id]','login',true,'','static'),
  ('zhishu','/x/hottweets','public',true,'','static'),
  ('guoxue','/','public',true,'','static'),
  ('guoxue','/recipes','public',true,'','static'),
  ('guoxue','/recipes/[id]','public',true,'','static'),
  ('guoxue','/recipes/edit/[id]','login',true,'','static'),
  ('wealth','/','public',true,'','static'),
  ('wealth','/career','public',true,'','static'),
  ('wealth','/career/applications','login',true,'','static'),
  ('wealth','/career/jobs','public',true,'','static'),
  ('wealth','/career/jobs/[id]','public',true,'','static'),
  ('wealth','/growth/time','login',true,'','static'),
  ('wealth','/invest','login',true,'','static'),
  ('wealth','/invest/assets','login',true,'','static'),
  ('wealth','/invest/dca','login',true,'','static'),
  ('wealth','/invest/portfolio','login',true,'','static'),
  ('wealth','/invest/rebalance','login',true,'','static'),
  ('wealth','/learn/books','public',true,'','static'),
  ('wealth','/learn/books/[id]','public',true,'','static'),
  ('wealth','/learn/paths/[slug]','public',true,'','static'),
  ('wealth','/me','login',true,'','static'),
  ('wealth','/me/notes','login',true,'','static'),
  ('wealth','/me/reminders','login',true,'','static'),
  ('wealth','/side','public',true,'','static'),
  ('wealth','/side/channels','public',true,'','static'),
  ('wealth','/side/ledger','login',true,'','static'),
  ('wealth','/side/projects','login',true,'','static'),
  ('wealth','/side/projects/[id]','login',true,'','static')
on conflict (site, url) do update set permission_type = excluded.permission_type, is_active = true, updated_at = now();

-- ── migrations/2026-11-16-page-rule.sql ──
-- page_rule：老站 sys_pages（MySQL jeecg_ysy）迁到 zhishu PG 的 public.page_rule
-- 生成日期 2026-11-16；幂等（if not exists / on conflict do update）
-- 说明：746 行全迁，含 3 行 is_active=0（停用不等于不存在，以后可恢复）

create table if not exists public.page_rule (
  site            text not null check (site in ('zhishu','guoxue','wealth')),
  url             text not null,
  permission_type text not null check (permission_type in ('public','vip','login','admin')),
  is_active       boolean not null default true,
  title           text not null default '',
  page_kind       text not null default 'static',
  updated_at      timestamptz not null default now(),
  constraint page_rule_pkey primary key (site, url)
);
create index if not exists page_rule_site_active_idx on public.page_rule (site, is_active);

insert into public.page_rule (site, url, permission_type, is_active, title, page_kind) values
  ('zhishu','/cms/benchmark/xa009','public',true,'标杆账号详情','detail'),
  ('zhishu','/about','public',true,'关于智枢','static'),
  ('zhishu','/articles','public',true,'articles','static'),
  ('zhishu','/bbs','public',true,'社区论坛','static'),
  ('zhishu','/black-room','public',true,'休息一下','static'),
  ('zhishu','/business','public',true,'战略规划','static'),
  ('zhishu','/changelog','public',true,'系统更新记录','static'),
  ('zhishu','/cms','public',true,'cms','static'),
  ('zhishu','/compare','public',true,'产品对比','static'),
  ('zhishu','/contact','public',true,'联系我们','static'),
  ('zhishu','/fortune','public',true,'资产配置 (/fortune)','static'),
  ('zhishu','/graph','public',true,'graph','static'),
  ('zhishu','/group','public',true,'group','static'),
  ('zhishu','/groupChat','public',true,'群组聊天室','static'),
  ('wealth','/learn','public',true,'学习中心','static'),
  ('zhishu','/message','public',true,'消息中心','static'),
  ('zhishu','/page','public',true,'首页 (/page)','static'),
  ('zhishu','/pim','public',true,'pim','static'),
  ('zhishu','/privacy','public',true,'隐私政策','static'),
  ('zhishu','/terms','public',true,'用户协议','static'),
  ('zhishu','/trading','public',true,'认识自己 · 测评','static'),
  ('zhishu','/vipte','public',true,'vipte','static'),
  ('zhishu','/admin/class','public',true,'系统分类管理','static'),
  ('zhishu','/admin/comment','public',true,'comment','static'),
  ('zhishu','/admin/dict','public',true,'字典编码','static'),
  ('zhishu','/admin/far','public',true,'标记种类','static'),
  ('zhishu','/admin/files','public',true,'files','static'),
  ('zhishu','/admin/log','public',true,'访问日志统计','static'),
  ('zhishu','/admin/search','public',true,'加载失败','static'),
  ('zhishu','/admin/system','public',true,'system','static'),
  ('zhishu','/admin/task','public',true,'定时任务','static'),
  ('zhishu','/admin/tg','public',true,'Telegram Bot 事件日志','static'),
  ('zhishu','/admin/tickflow','public',true,'TickFlow 数据同步','static'),
  ('zhishu','/admin/user','public',true,'user','static'),
  ('zhishu','/admin/word','public',true,'ID','static'),
  ('zhishu','/ai/algorithms','public',true,'基础算法','static'),
  ('zhishu','/ai/cases','public',true,'智能客服机器人','static'),
  ('zhishu','/ai/chat','public',true,'chat (/ai/chat)','static'),
  ('zhishu','/ai/core','public',true,'RAG 检索增强生成','static'),
  ('zhishu','/ai/deploy','public',true,'本地部署指南','static'),
  ('zhishu','/ai/gpu','public',true,'GPU 租用服务商','static'),
  ('zhishu','/ai/hardware','public',true,'推荐电脑配置','static'),
  ('zhishu','/ai/models','public',true,'AI 模型库','static'),
  ('zhishu','/ai/prompts','public',true,'prompts','static'),
  ('zhishu','/ai/quantization','public',true,'📊 大模型量化版本对比','static'),
  ('zhishu','/ai/skill','public',true,'skill','static'),
  ('zhishu','/article/[id]','public',true,'详情页 /article/[id]','detail'),
  ('zhishu','/business/jyfx','public',true,'经营分析','static'),
  ('zhishu','/business/xq','public',true,'《真需求》','static'),
  ('zhishu','/chat/[id]','public',true,'详情页 /chat/[id]','detail'),
  ('zhishu','/cms/album','public',true,'album','static'),
  ('zhishu','/cms/codes','public',true,'codes','static'),
  ('zhishu','/cms/course','public',true,'course','static'),
  ('zhishu','/cms/image','public',true,'image','static'),
  ('zhishu','/cms/interview','public',true,'interview','static'),
  ('zhishu','/cms/magic','public',true,'选择决定命运','static'),
  ('zhishu','/cms/questionBanks','public',true,'questionBanks','static'),
  ('zhishu','/cms/questions','public',true,'questions','static'),
  ('zhishu','/cms/random-sentence','public',true,'金句志','static'),
  ('zhishu','/cms/sentences','public',true,'sentences','static'),
  ('zhishu','/cms/sites','public',true,'sites','static'),
  ('zhishu','/cms/softs','public',true,'softs','static'),
  ('zhishu','/cms/speech','public',true,'speech','static'),
  ('zhishu','/cms/tags','public',true,'标签中心','static'),
  ('zhishu','/cms/term','public',true,'term (/cms/term)','static'),
  ('zhishu','/compare/[id]','public',true,'详情页 /compare/[id]','detail'),
  ('zhishu','/content/[id]','public',true,'内容暂未配置独立详情页','detail'),
  ('zhishu','/fortune/etf-ranking','public',true,'AI ETF 轮动排名','static'),
  ('wealth','/growth/liaofan','public',true,'liaofan','static'),
  ('wealth','/growth/viewpoint','public',true,'viewpoint','static'),
  ('wealth','/learn/[subject]','public',true,'列表页 /learn/[subject]','list'),
  ('wealth','/learn/knowledge','public',true,'知识点库','static'),
  ('wealth','/learn/lessons','public',true,'关卡管理','static'),
  ('wealth','/learn/progress','public',true,'我的学习','static'),
  ('wealth','/learn/records','public',true,'答题记录','static'),
  ('wealth','/learn/routes','public',true,'学习路线','static'),
  ('wealth','/learn/wrong','public',true,'错题本','static'),
  ('zhishu','/message/[id]','public',true,'详情页 /message/[id]','detail'),
  ('zhishu','/pick/brands','public',true,'品牌管理','static'),
  ('zhishu','/pick/categories','public',true,'分类管理','static'),
  ('zhishu','/pick/computer','public',true,'电脑性能释放天梯图','static'),
  ('zhishu','/pick/lcd','public',true,'lcd','static'),
  ('zhishu','/pick/parameters','public',true,'parameters','static'),
  ('zhishu','/pick/product-parameter-values','public',true,'product parameter values','static'),
  ('zhishu','/pick/products','public',true,'产品管理','static'),
  ('zhishu','/pim/affair','public',true,'affair (/pim/affair)','static'),
  ('zhishu','/pim/ask','public',true,'ask','static'),
  ('zhishu','/pim/choose','public',true,'个人决策','static'),
  ('zhishu','/pim/habit-checkin','public',true,'habit checkin','static'),
  ('zhishu','/pim/model','public',true,'model (/pim/model)','static'),
  ('zhishu','/pim/plans','public',true,'plans','static'),
  ('zhishu','/pim/principles','public',true,'principles (/pim/principles)','static'),
  ('zhishu','/pim/record','public',true,'record (/pim/record)','static'),
  ('zhishu','/pim/sop','public',true,'sop','static'),
  ('zhishu','/pim/time-value','public',true,'time value (/pim/time-value)','static'),
  ('zhishu','/pim/zstx','public',true,'zstx','static'),
  ('zhishu','/resource/[id]','public',true,'详情页 /resource/[id]','detail'),
  ('guoxue','/tcm/diagnosis','public',true,'舌诊','static'),
  ('guoxue','/tcm/health','public',true,'health','static'),
  ('guoxue','/tcm/herbs','public',true,'herbs','static'),
  ('guoxue','/tcm/hxs','public',true,'胡希恕讲伤寒论','static'),
  ('zhishu','/term/[id]','public',true,'详情页 /term/[id]','detail'),
  ('zhishu','/term/quiz','public',true,'quiz','static'),
  ('zhishu','/test/rich-text','public',true,'rich text','static'),
  ('zhishu','/trading/asset-allocation','public',true,'资产配置 (/trading/asset-allocation)','static'),
  ('zhishu','/trading/assetRanking','public',true,'资产概览','static'),
  ('zhishu','/trading/backtest','public',true,'策略回测','static'),
  ('zhishu','/trading/buy-timing','public',true,'买入择时','static'),
  ('zhishu','/trading/community','public',true,'我的均线趋势交易体系','static'),
  ('zhishu','/trading/dashboard','public',true,'每日任务','static'),
  ('zhishu','/trading/emotion','public',true,'emotion','static'),
  ('zhishu','/trading/etf','login',true,'ETF市场','static'),
  ('zhishu','/trading/etf-ranking','public',true,'AI ETF 轮动排名 (/trading/etf-ranking)','static'),
  ('zhishu','/trading/fund','vip',true,'详细对比：场内 vs 场外基金','static'),
  ('zhishu','/trading/indicator','vip',true,'indicator','static'),
  ('zhishu','/trading/investment','vip',true,'投资管理 (/trading/investment)','static'),
  ('zhishu','/trading/journal','public',true,'交易日志','static'),
  ('zhishu','/trading/learn','public',true,'为什么要理财','static'),
  ('zhishu','/trading/levels','public',true,'热血入场','static'),
  ('zhishu','/trading/opinion','login',true,'投资观点','static'),
  ('zhishu','/trading/portfolio','vip',true,'持仓管理 (/trading/portfolio)','static'),
  ('zhishu','/trading/prediction','public',true,'投资预测系统 (/trading/prediction)','static'),
  ('zhishu','/trading/risk','public',true,'职业交易员交易体系中的风控管理 (/trading/risk)','static'),
  ('zhishu','/trading/sell-timing','public',true,'卖出择时','static'),
  ('zhishu','/trading/simulator','public',true,'模拟交易','static'),
  ('zhishu','/trading/strategy','vip',true,'长线价值类','static'),
  ('zhishu','/trading/system','public',true,'核心理念','static'),
  ('zhishu','/trading/watchlist','login',true,'我的自选','static'),
  ('zhishu','/user/invite','public',true,'学习需要同伴','static'),
  ('zhishu','/user/log','public',true,'我的足迹','static'),
  ('zhishu','/user/register','public',true,'注册账号','static'),
  ('zhishu','/user/share','public',true,'学得更牢','static'),
  ('zhishu','/vip/money','public',true,'让钱为你工作','static'),
  ('zhishu','/admin/ai/knowledge','public',true,'knowledge','static'),
  ('zhishu','/admin/ai/knowledge-chat','public',true,'knowledge chat','static'),
  ('zhishu','/admin/ai/knowledge-doc','public',true,'knowledge doc','static'),
  ('zhishu','/admin/ai/log','public',true,'AI 日志管理','static'),
  ('zhishu','/admin/ai/model','public',true,'AI 模型管理','static'),
  ('zhishu','/admin/ai/task','public',true,'AI 任务（工作流）管理','static'),
  ('zhishu','/admin/ai/vector','public',true,'vector','static'),
  ('zhishu','/admin/cms/link','public',true,'link','static'),
  ('zhishu','/admin/dict/[code]','public',true,'详情页 /admin/dict/[code]','detail'),
  ('zhishu','/admin/files/oss','public',true,'设为默认存储','static'),
  ('zhishu','/admin/fortune/indicator-data','public',true,'金融指标数据管理','static'),
  ('zhishu','/admin/fortune/opinion','public',true,'观点管理 (/admin/fortune/opinion)','static'),
  ('zhishu','/ai/algorithms/basics','public',true,'基础算法 (/ai/algorithms/basics)','static'),
  ('zhishu','/ai/algorithms/deep-learning','public',true,'深度学习','static'),
  ('zhishu','/ai/algorithms/dqn','public',true,'DQN 深度Q网络','static'),
  ('zhishu','/ai/algorithms/machine-learning','public',true,'数据收集','static'),
  ('zhishu','/ai/algorithms/nlp','public',true,'NLP 自然语言处理','static'),
  ('zhishu','/ai/algorithms/policy-gradient','public',true,'策略梯度算法','static'),
  ('zhishu','/ai/algorithms/reinforcement-learning','public',true,'强化学习','static'),
  ('zhishu','/ai/core/agent','public',true,'自动化研究','static'),
  ('zhishu','/ai/core/embedding','public',true,'语义搜索','static'),
  ('zhishu','/ai/core/fine-tuning','public',true,'Fine-tuning 微调','static'),
  ('zhishu','/ai/core/function-calling','public',true,'智能日程助手','static'),
  ('zhishu','/ai/core/rag','public',true,'RAG 检索增强生成 (/ai/core/rag)','static'),
  ('zhishu','/ai/prompt/[id]','public',true,'详情页 /ai/prompt/[id]','detail'),
  ('zhishu','/ai/skill/[id]','public',true,'详情页 /ai/skill/[id]','detail'),
  ('zhishu','/ai/study/prompt','public',true,'AI 提示词的底层逻辑','static'),
  ('zhishu','/article/edit/[id]','vip',true,'详情页 /article/edit/[id]','detail'),
  ('zhishu','/bbs/forums/[id]','public',true,'详情页 /bbs/forums/[id]','detail'),
  ('zhishu','/bbs/threads/[id]','public',true,'详情页 /bbs/threads/[id]','detail'),
  ('zhishu','/business/fx/jp','public',true,'jp','static'),
  ('zhishu','/business/fx/sc','public',true,'市场分析：企业的“航海图”与“天气预报”','static'),
  ('zhishu','/cms/album/[id]','public',true,'详情页 /cms/album/[id]','detail'),
  ('zhishu','/cms/book/[id]','public',true,'详情页 /cms/book/[id]','detail'),
  ('zhishu','/cms/bookList/[id]','public',true,'详情页 /cms/bookList/[id]','detail'),
  ('zhishu','/cms/code/[id]','public',true,'详情页 /cms/code/[id]','detail'),
  ('zhishu','/cms/course/[id]','public',true,'课程内容','detail'),
  ('zhishu','/cms/image/[id]','public',true,'详情页 /cms/image/[id]','detail'),
  ('zhishu','/cms/interview/[id]','public',true,'详情页 /cms/interview/[id]','detail'),
  ('zhishu','/cms/interview/new','public',true,'new','static'),
  ('zhishu','/cms/interview/practice','public',true,'模拟做题（自评模式）','static'),
  ('zhishu','/cms/link/[id]','public',true,'详情页 /cms/link/[id]','detail'),
  ('zhishu','/cms/people/[id]','public',true,'详情页 /cms/people/[id]','detail'),
  ('zhishu','/cms/question/[id]','public',true,'详情页 /cms/question/[id]','detail'),
  ('zhishu','/cms/question/new','public',true,'new (/cms/question/new)','static'),
  ('zhishu','/cms/questionBanks/[id]','public',true,'详情页 /cms/questionBanks/[id]','detail'),
  ('zhishu','/cms/sentence/[id]','public',true,'详情页 /cms/sentence/[id]','detail'),
  ('zhishu','/cms/site/[id]','public',true,'详情页 /cms/site/[id]','detail'),
  ('zhishu','/cms/soft/[id]','public',true,'详情页 /cms/soft/[id]','detail'),
  ('zhishu','/cms/speech/[id]','public',true,'详情页 /cms/speech/[id]','detail'),
  ('zhishu','/cms/term/[id]','public',true,'详情页 /cms/term/[id]','detail'),
  ('zhishu','/cms/term/quiz','public',true,'术语知识 · 测验中心','static'),
  ('zhishu','/compare/product/[id]','public',true,'产品详情','detail'),
  ('zhishu','/fortune/index/[code]','public',true,'指数走势','detail'),
  ('zhishu','/fortune/prediction/ndx','public',true,'技术分析','static'),
  ('zhishu','/fortune/stock/[code]','public',true,'价格走势','detail'),
  ('zhishu','/fortune/study/decision-model','public',true,'决策模型：用框架替代直觉做投资决策','static'),
  ('zhishu','/fortune/study/drawdown-management','public',true,'回撤管理：活下来比赚更多更重要','static'),
  ('zhishu','/fortune/study/execution','public',true,'即时满足 vs 延迟满足','static'),
  ('zhishu','/fortune/study/external-factors','public',true,'外部因素：黑天鹅与灰犀牛，你无法预测但可以准备','static'),
  ('zhishu','/fortune/study/family-office','public',true,'投资管理 (/fortune/study/family-office)','static'),
  ('zhishu','/fortune/study/interest-misalignment','public',true,'利益错位：卖给你理财的人，赚的不是你的钱','static'),
  ('zhishu','/fortune/study/macro-superstition','public',true,'宏观迷信：普通人不该依赖宏观经济做决策','static'),
  ('zhishu','/fortune/study/overconfidence','public',true,'频繁交易','static'),
  ('zhishu','/fortune/study/position-management','public',true,'单一标的不超过20%','static'),
  ('zhishu','/fortune/study/private-fund','public',true,'私募基金：高门槛背后的机会与陷阱','static'),
  ('zhishu','/fortune/study/reits','public',true,'REITs等新工具：房产证券化的入门路径','static'),
  ('zhishu','/fortune/study/risk-essence','public',true,'风险本质：真正的风险是"跌一半后能否扛住"','static'),
  ('zhishu','/fortune/study/timing-trap','public',true,'择时陷阱：为什么"低买高卖"很难实现？','static'),
  ('zhishu','/fortune/study/trust-planning','public',true,'信托规划：高净值人群的财富保护伞','static'),
  ('zhishu','/fortune/tutorial/top-bottom-structure','public',true,'上升趋势','static'),
  ('wealth','/growth/choose/10-10-10','public',true,'10-10-10 法则','static'),
  ('wealth','/growth/choose/5w2h','public',true,'做什么','static'),
  ('wealth','/growth/choose/ai-ml','public',true,'AI 与机器学习','static'),
  ('wealth','/growth/choose/brainstorming','public',true,'头脑风暴 (Brainstorming)','static'),
  ('wealth','/growth/choose/cba','public',true,'成本效益分析','static'),
  ('wealth','/growth/choose/decision-matrix','public',true,'决策矩阵','static'),
  ('wealth','/growth/choose/decision-tree','public',true,'决策树 (Decision Tree)','static'),
  ('wealth','/growth/choose/delphi','public',true,'德尔斐法 (Delphi Method)','static'),
  ('wealth','/growth/choose/mckinsey-7s','public',true,'麦肯锡 7S 模型','static'),
  ('wealth','/growth/choose/mece','public',true,'MECE 原则','static'),
  ('wealth','/growth/choose/pareto','public',true,'帕累托法则 (80/20)','static'),
  ('wealth','/growth/choose/second-order','public',true,'二阶思维','static'),
  ('wealth','/growth/choose/six-hats','public',true,'白帽','static'),
  ('wealth','/growth/choose/statistical-theory','public',true,'统计决策理论','static'),
  ('wealth','/growth/choose/swot','public',true,'SWOT 分析','static'),
  ('wealth','/growth/enlightenment/test','public',true,'选择测试层次','static'),
  ('wealth','/growth/human-nature/analysis','public',true,'直面人性的阴暗面','static'),
  ('wealth','/growth/human-nature/assessment','public',true,'认识你自己的科学工具','static'),
  ('wealth','/growth/human-nature/basics','public',true,'理解人性的底层逻辑','static'),
  ('wealth','/growth/human-nature/ei','public',true,'做情绪的主人','static'),
  ('wealth','/growth/human-nature/ethics','public',true,'在两难中做出正确选择','static'),
  ('wealth','/growth/human-nature/motivation','public',true,'看透行为背后的“为什么”','static'),
  ('wealth','/growth/human-nature/patterns','public',true,'跳出思维陷阱','static'),
  ('wealth','/growth/human-nature/relationships','public',true,'经营高质量的人际关系','static'),
  ('wealth','/growth/human-nature/social','public',true,'看懂群体的力量','static'),
  ('wealth','/growth/model/bayes','public',true,'bayes','static'),
  ('wealth','/growth/model/communication','public',true,'海豚效应','static'),
  ('wealth','/growth/model/creativity','public',true,'SCAMPER创新思维','static'),
  ('wealth','/growth/model/decision','public',true,'决策六模型','static'),
  ('wealth','/growth/model/decision-tree','public',true,'选择节点','static'),
  ('wealth','/growth/model/emotional','public',true,'共情四问图','static'),
  ('wealth','/growth/model/empathy','public',true,'高效倾听模型','static'),
  ('wealth','/growth/model/execution','public',true,'巴菲特清单法','static'),
  ('wealth','/growth/model/firstThink','public',true,'firstThink','static'),
  ('wealth','/growth/model/goal','public',true,'5W2H分析法','static'),
  ('wealth','/growth/model/integration','public',true,'杠杆思维模型','static'),
  ('wealth','/growth/model/leadership','public',true,'情景领导力模型','static'),
  ('wealth','/growth/model/marketing','public',true,'人货场理论','static'),
  ('wealth','/growth/model/minimax','public',true,'你是玩家','static'),
  ('wealth','/growth/model/ooda-cycle','public',true,'观察 Observe','static'),
  ('wealth','/growth/model/planning','public',true,'商业模型画布','static'),
  ('wealth','/growth/model/progress','public',true,'progress','static'),
  ('wealth','/growth/model/recognition','public',true,'马斯洛需求层次','static'),
  ('wealth','/growth/model/review','public',true,'10步高效复盘法','static'),
  ('wealth','/growth/model/storytelling','public',true,'麦基故事原理','static'),
  ('wealth','/growth/model/think','public',true,'系统性思维','static'),
  ('wealth','/growth/model/thinking','public',true,'逆向思维模型','static'),
  ('wealth','/growth/model/time-matrix','public',true,'time matrix','static'),
  ('wealth','/growth/model/wealth','public',true,'复利思维模型','static'),
  ('wealth','/growth/principles/decision','public',true,'逆向思考','static'),
  ('wealth','/growth/principles/growth','public',true,'复利效应','static'),
  ('wealth','/growth/principles/life','public',true,'健康第一','static'),
  ('wealth','/growth/principles/work','public',true,'结果导向','static'),
  ('wealth','/growth/video-marketing/account-setup','public',true,'头像与昵称','static'),
  ('wealth','/growth/video-marketing/business-positioning','public',true,'广告收入','static'),
  ('wealth','/growth/video-marketing/content-positioning','public',true,'内容定位','static'),
  ('wealth','/growth/video-marketing/differentiation-planning','public',true,'人设差异','static'),
  ('wealth','/growth/xmt/db','public',true,'db','static'),
  ('wealth','/growth/xmt/dw','public',true,'dw','static'),
  ('wealth','/growth/xmt/pt','public',true,'全网主流平台深度解析','static'),
  ('wealth','/growth/xmt/sd','public',true,'避免盲目跟风','static'),
  ('wealth','/growth/xmt/xhs','public',true,'小红书运营实战宝典','static'),
  ('wealth','/growth/xmt/zh','public',true,'zh','static'),
  ('wealth','/growth/yxfz/antifragile','public',true,'反脆弱性','static'),
  ('wealth','/growth/yxfz/attraction','public',true,'attraction','static'),
  ('wealth','/growth/yxfz/black-swan','public',true,'black swan','static'),
  ('wealth','/growth/yxfz/broken-window','public',true,'破窗效应','static'),
  ('wealth','/growth/yxfz/causality','public',true,'因果律','static'),
  ('wealth','/growth/yxfz/chaos-order','public',true,'混沌与秩序','static'),
  ('wealth','/growth/yxfz/compound-effect','public',true,'复利效应 (/growth/yxfz/compound-effect)','static'),
  ('wealth','/growth/yxfz/energy-conservation','public',true,'能量守恒与转化','static'),
  ('wealth','/growth/yxfz/entropy','public',true,'熵增定律','static'),
  ('wealth','/growth/yxfz/inspired-action','public',true,'灵感行动','static'),
  ('wealth','/growth/yxfz/jungle-law','public',true,'丛林法则','static'),
  ('wealth','/growth/yxfz/oneness','public',true,'万物合一','static'),
  ('wealth','/growth/yxfz/opportunity-cost','public',true,'加班升职','static'),
  ('wealth','/growth/yxfz/pareto-principle','public',true,'80/20法则 (帕累托法则)','static'),
  ('wealth','/growth/yxfz/periodicity','public',true,'周期性与律动','static'),
  ('wealth','/growth/yxfz/quality-quantity','public',true,'量变 / 质变','static'),
  ('wealth','/growth/yxfz/survivor-bias','public',true,'幸存者偏差','static'),
  ('wealth','/growth/yxfz/vibration','public',true,'振动法则','static'),
  ('wealth','/growth/yxfz/willpower','public',true,'willpower','static'),
  ('wealth','/growth/yxfz/yin-yang','public',true,'对立统一 / 阴阳平衡','static'),
  ('guoxue','/gx/dx/swk','public',true,'十二生旺库','static'),
  ('guoxue','/gx/dx/xchh','public',true,'形冲合会','static'),
  ('guoxue','/gx/fs/rxxw','public',true,'风水 · 最好的风水在人心修为','static'),
  ('guoxue','/gx/stratagems/[id]','public',true,'详情页 /gx/stratagems/[id]','detail'),
  ('guoxue','/gx/stratagems/sandbox','public',true,'战国争霸','static'),
  ('guoxue','/gx/stratagems/test','public',true,'测试完成！','static'),
  ('guoxue','/gx/wudu/chen','public',true,'chen','static'),
  ('guoxue','/gx/wudu/chi','public',true,'chi','static'),
  ('guoxue','/gx/wudu/man','public',true,'man','static'),
  ('guoxue','/gx/wudu/tan','public',true,'tan','static'),
  ('guoxue','/gx/wudu/yi','public',true,'yi','static'),
  ('wealth','/learn/[subject]/[stage]','public',true,'关卡路径','list'),
  ('wealth','/learn/path/[routeId]','public',true,'详情页 /learn/path/[routeId]','detail'),
  ('wealth','/learn/record/[logId]','public',true,'详情页 /learn/record/[logId]','detail'),
  ('wealth','/learn/session/[lessonId]','public',true,'详情页 /learn/session/[lessonId]','detail'),
  ('zhishu','/pick/product/[id]','public',true,'产品未找到','detail'),
  ('zhishu','/pim/choose/[id]','public',true,'未找到该决策工具','detail'),
  ('zhishu','/pim/choose/critical-choices','public',true,'critical choices','static'),
  ('zhishu','/pim/events/[id]','public',true,'详情页 /pim/events/[id]','detail'),
  ('zhishu','/pim/habit/[id]','public',true,'详情页 /pim/habit/[id]','detail'),
  ('zhishu','/pim/model/[id]','public',true,'未找到该能力模型','detail'),
  ('zhishu','/pim/model/enlightenment','public',true,'enlightenment (/pim/model/enlightenment)','static'),
  ('zhishu','/pim/model/metacognition','public',true,'元认知启动器','static'),
  ('zhishu','/pim/principles/[id]','public',true,'详情页 /pim/principles/[id]','detail'),
  ('zhishu','/pim/sop/[id]','public',true,'详情页 /pim/sop/[id]','detail'),
  ('zhishu','/pim/sop/new','public',true,'new (/pim/sop/new)','static'),
  ('zhishu','/resource/edit/[id]','vip',true,'详情页 /resource/edit/[id]','detail'),
  ('zhishu','/shop/goods/[id]','public',true,'非常满意','detail'),
  ('guoxue','/tcm/ask/ai','public',true,'ai (/tcm/ask/ai)','static'),
  ('guoxue','/tcm/ask/fill','public',true,'缺少分享码','static'),
  ('guoxue','/tcm/ask/method','public',true,'method','static'),
  ('guoxue','/tcm/ask/new','public',true,'选择问诊模板','static'),
  ('guoxue','/tcm/ask/templates','public',true,'templates','static'),
  ('guoxue','/tcm/case/[id]','public',true,'详情页 /tcm/case/[id]','detail'),
  ('guoxue','/tcm/diagnosis/bianzheng','public',true,'bianzheng','static'),
  ('guoxue','/tcm/diagnosis/comprehensive','public',true,'comprehensive','static'),
  ('guoxue','/tcm/diagnosis/pulse','public',true,'pulse','static'),
  ('guoxue','/tcm/diagnosis/tongue','public',true,'tongue','static'),
  ('guoxue','/tcm/disease/[id]','public',true,'详情页 /tcm/disease/[id]','detail'),
  ('guoxue','/tcm/doctor/[id]','public',true,'详情页 /tcm/doctor/[id]','detail'),
  ('guoxue','/tcm/experience/[id]','public',true,'详情页 /tcm/experience/[id]','detail'),
  ('guoxue','/tcm/explain/[id]','public',true,'详情页 /tcm/explain/[id]','detail'),
  ('guoxue','/tcm/health/action','public',true,'饮食管理','static'),
  ('guoxue','/tcm/health/assessment','public',true,'健康自测系统','static'),
  ('guoxue','/tcm/health/exercise','public',true,'exercise','static'),
  ('guoxue','/tcm/health/habit','public',true,'habit (/tcm/health/habit)','static'),
  ('guoxue','/tcm/health/inquiry','login',true,'inquiry (/tcm/health/inquiry)','static'),
  ('guoxue','/tcm/health/js','public',true,'js','static'),
  ('guoxue','/tcm/health/log','public',true,'log','static'),
  ('guoxue','/tcm/health/truth','public',true,'真正的养生在于平衡','static'),
  ('guoxue','/tcm/herbs/[id]','public',true,'详情页 /tcm/herbs/[id]','detail'),
  ('guoxue','/tcm/meridian/[id]','public',true,'详情页 /tcm/meridian/[id]','detail'),
  ('guoxue','/tcm/meridian/extra','public',true,'阳脉之海','static'),
  ('guoxue','/tcm/meridian/primary','public',true,'十二正经','static'),
  ('guoxue','/tcm/point/[id]','public',true,'详情页 /tcm/point/[id]','detail'),
  ('guoxue','/tcm/recipes/[id]','public',true,'详情页 /tcm/recipes/[id]','detail'),
  ('zhishu','/trading/etf/[code]','login',true,'详情页 /trading/etf/[code]','detail'),
  ('zhishu','/trading/etf/compare','login',true,'compare','static'),
  ('zhishu','/trading/etf/signal-filter','login',true,'按信号筛选 ETF','static'),
  ('zhishu','/trading/fund/[code]','public',true,'净值走势','detail'),
  ('zhishu','/trading/index/[code]','public',true,'指数走势 (/trading/index/[code])','detail'),
  ('zhishu','/trading/indicator/[id]','public',true,'详情页 /trading/indicator/[id]','detail'),
  ('zhishu','/trading/investment/etf','public',true,'场内ETF','static'),
  ('zhishu','/trading/investment/fund','public',true,'场外基金','static'),
  ('zhishu','/trading/investment/index','public',true,'指数行情','static'),
  ('zhishu','/trading/investment/stock','public',true,'股票市场','static'),
  ('zhishu','/trading/learn/allocation','public',true,'核心原则','static'),
  ('zhishu','/trading/learn/assets','public',true,'资产分类','static'),
  ('zhishu','/trading/learn/cash','public',true,'现金管理原则','static'),
  ('zhishu','/trading/learn/compound','public',true,'数学本质','static'),
  ('zhishu','/trading/learn/deflation','vip',true,'应对通缩：未来8年的生存指南 (/trading/learn/deflation)','static'),
  ('zhishu','/trading/learn/diversification','public',true,'多元分散：为何不要押注单一资产？','static'),
  ('zhishu','/trading/learn/economiccycle','vip',true,'economiccycle','static'),
  ('zhishu','/trading/learn/final','public',true,'智枢量化','static'),
  ('zhishu','/trading/learn/funds','public',true,'基金分类','static'),
  ('zhishu','/trading/learn/income','login',true,'收入双引擎','static'),
  ('zhishu','/trading/learn/index','public',true,'index','static'),
  ('zhishu','/trading/learn/insurance','public',true,'保险本质','static'),
  ('zhishu','/trading/learn/investment-tools','public',true,'掌握投资工具 · 财富自由知识地图','static'),
  ('zhishu','/trading/learn/market-rules','public',true,'理解市场规律 · 财富自由知识地图','static'),
  ('zhishu','/trading/learn/mindset','public',true,'mindset','static'),
  ('zhishu','/trading/learn/money','public',true,'money','static'),
  ('zhishu','/trading/learn/planning','public',true,'生命周期','static'),
  ('zhishu','/trading/learn/portfolio','public',true,'训练目标','static'),
  ('zhishu','/trading/learn/portfolio-building','public',true,'搭建投资组合 · 财富自由知识地图','static'),
  ('zhishu','/trading/learn/pyramid','public',true,'自己开一家独立餐馆','static'),
  ('zhishu','/trading/learn/self-awareness','public',true,'认清自己 · 财富自由知识地图','static'),
  ('zhishu','/trading/learn/strategy','public',true,'核心逻辑','static'),
  ('zhishu','/trading/learn/why','public',true,'抗通胀','static'),
  ('zhishu','/trading/manage/portfolio','public',true,'portfolio','static'),
  ('zhishu','/trading/manage/position','vip',true,'position','static'),
  ('zhishu','/trading/manage/strategy','public',true,'strategy','static'),
  ('zhishu','/trading/opinion/[id]','public',true,'观点详情','detail'),
  ('zhishu','/trading/prediction/ndx','public',true,'技术分析 (/trading/prediction/ndx)','static'),
  ('zhishu','/trading/rules/assets-buy','public',true,'什么资产能买？','static'),
  ('zhishu','/trading/rules/discipline','public',true,'discipline','static'),
  ('zhishu','/trading/rules/how-much','public',true,'how much','static'),
  ('zhishu','/trading/rules/where-to-buy','public',true,'where to buy','static'),
  ('zhishu','/trading/stock/[code]','public',true,'价格走势 (/trading/stock/[code])','detail'),
  ('zhishu','/trading/study/decision-model','public',true,'决策模型：用框架替代直觉做投资决策 (/trading/study/decision-model)','static'),
  ('zhishu','/trading/study/drawdown-management','public',true,'回撤管理：活下来比赚更多更重要 (/trading/study/drawdown-management)','static'),
  ('zhishu','/trading/study/execution','public',true,'即时满足 vs 延迟满足 (/trading/study/execution)','static'),
  ('zhishu','/trading/study/external-factors','public',true,'外部因素：黑天鹅与灰犀牛，你无法预测但可以准备 (/trading/study/external-factors)','static'),
  ('zhishu','/trading/study/family-office','public',true,'投资管理 (/trading/study/family-office)','static'),
  ('zhishu','/trading/study/fk','public',true,'fk','static'),
  ('zhishu','/trading/study/index','public',true,'index (/trading/study/index)','static'),
  ('zhishu','/trading/study/interest-misalignment','public',true,'利益错位：卖给你理财的人，赚的不是你的钱 (/trading/study/interest-misalignment)','static'),
  ('zhishu','/trading/study/lossMoney','public',true,'lossMoney','static'),
  ('zhishu','/trading/study/macro-superstition','public',true,'宏观迷信：普通人不该依赖宏观经济做决策 (/trading/study/macro-superstition)','static'),
  ('zhishu','/trading/study/overconfidence','public',true,'频繁交易 (/trading/study/overconfidence)','static'),
  ('zhishu','/trading/study/path','vip',true,'财富觉醒','static'),
  ('zhishu','/trading/study/poorRich','vip',true,'poorRich','static'),
  ('zhishu','/trading/study/position-management','public',true,'单一标的不超过20% (/trading/study/position-management)','static'),
  ('zhishu','/trading/study/private-fund','public',true,'私募基金：高门槛背后的机会与陷阱 (/trading/study/private-fund)','static'),
  ('zhishu','/trading/study/property','vip',true,'property','static'),
  ('zhishu','/trading/study/reits','public',true,'REITs等新工具：房产证券化的入门路径 (/trading/study/reits)','static'),
  ('zhishu','/trading/study/risk-essence','public',true,'风险本质：真正的风险是"跌一半后能否扛住" (/trading/study/risk-essence)','static'),
  ('zhishu','/trading/study/safety-margin','public',true,'安全边际：好公司≠好股票，价格才是关键','static'),
  ('zhishu','/trading/study/sp','public',true,'股市利益金字塔','static'),
  ('zhishu','/trading/study/trust-planning','public',true,'信托规划：高净值人群的财富保护伞 (/trading/study/trust-planning)','static'),
  ('zhishu','/trading/study/vipPath','vip',true,'新手阶段 (/trading/study/vipPath)','static'),
  ('zhishu','/trading/system/div','public',true,'分散投资教学','static'),
  ('zhishu','/trading/system/tech','public',true,'tech','static'),
  ('zhishu','/trading/tool/decision','public',true,'基本面','static'),
  ('zhishu','/trading/tool/income-assessment','public',true,'收入跃迁图','static'),
  ('zhishu','/trading/tool/position-management','public',true,'金字塔仓位法','static'),
  ('zhishu','/trading/tool/risk-assessment','vip',true,'风险评估测试','static'),
  ('zhishu','/trading/tool/rr','public',true,'盈亏比：投资世界的核心法则','static'),
  ('zhishu','/trading/tool/trade-plans','vip',true,'交易计划 (/trading/tool/trade-plans)','static'),
  ('zhishu','/trading/tool/wealth-assessment','public',true,'财富自由导航仪','static'),
  ('zhishu','/trading/tutorial/top-bottom-structure','public',true,'上升趋势 (/trading/tutorial/top-bottom-structure)','static'),
  ('zhishu','/user/ai/model','public',true,'model (/user/ai/model)','static'),
  ('zhishu','/user/ai/provider','public',true,'加载失败 (/user/ai/provider)','static'),
  ('zhishu','/admin/ai/knowledge/[id]','public',true,'文档列表','detail'),
  ('zhishu','/admin/ai/vector/sync','public',true,'sync','static'),
  ('zhishu','/cms/album/edit/[id]','vip',true,'详情页 /cms/album/edit/[id]','detail'),
  ('zhishu','/cms/book/edit/[id]','vip',true,'详情页 /cms/book/edit/[id]','detail'),
  ('zhishu','/cms/bookList/edit/[id]','vip',true,'书单不存在','detail'),
  ('zhishu','/cms/code/edit/[id]','vip',true,'代码片段不存在','detail'),
  ('zhishu','/cms/course/edit/[id]','vip',true,'详情页 /cms/course/edit/[id]','detail'),
  ('zhishu','/cms/image/edit/[id]','vip',true,'详情页 /cms/image/edit/[id]','detail'),
  ('zhishu','/cms/interview/[id]/edit','vip',true,'详情页 /cms/interview/[id]/edit','detail'),
  ('zhishu','/cms/interview/knowledge/[id]','public',true,'详情页 /cms/interview/knowledge/[id]','detail'),
  ('zhishu','/cms/interview/module/[id]','public',true,'详情页 /cms/interview/module/[id]','detail'),
  ('zhishu','/cms/interview/position/[id]','public',true,'详情页 /cms/interview/position/[id]','detail'),
  ('zhishu','/cms/link/edit/[id]','vip',true,'详情页 /cms/link/edit/[id]','detail'),
  ('zhishu','/cms/people/edit/[id]','vip',true,'详情页 /cms/people/edit/[id]','detail'),
  ('zhishu','/cms/question/[id]/practice','public',true,'判断题练习','detail'),
  ('zhishu','/cms/question/edit/[id]','vip',true,'详情页 /cms/question/edit/[id]','detail'),
  ('zhishu','/cms/sentence/edit/[id]','vip',true,'金句不存在','detail'),
  ('zhishu','/cms/soft/edit/[id]','vip',true,'详情页 /cms/soft/edit/[id]','detail'),
  ('zhishu','/cms/speech/edit/[id]','vip',true,'演讲不存在','detail'),
  ('wealth','/growth/criticalChoices/learning/[choiceId]','public',true,'暂无学习内容','detail'),
  ('wealth','/growth/enlightenment/test/[levelId]','public',true,'测试不存在','detail'),
  ('wealth','/growth/liaofan/diary/[id]','public',true,'详情页 /growth/liaofan/diary/[id]','detail'),
  ('wealth','/growth/liaofan/method/[id]','public',true,'详情页 /growth/liaofan/method/[id]','detail'),
  ('wealth','/growth/liaofan/review/[id]','public',true,'详情页 /growth/liaofan/review/[id]','detail'),
  ('wealth','/growth/model/execution/buffett-checklist','public',true,'巴菲特清单法 (/growth/model/execution/buffett-checklist)','static'),
  ('wealth','/growth/model/execution/checklist-management','public',true,'清单管理模型','static'),
  ('wealth','/growth/model/execution/eisenhower-matrix','public',true,'四象限时间管理','static'),
  ('wealth','/growth/model/execution/goal-tree-method','public',true,'目标树工作法','static'),
  ('wealth','/growth/model/execution/pomodoro-technique','public',true,'番茄时间管理法','static'),
  ('wealth','/growth/model/execution/quadrant-time-management','public',true,'四象限时间管理 (/growth/model/execution/quadrant-time-management)','static'),
  ('wealth','/growth/model/execution/smart-goals','public',true,'SMART目标原则','static'),
  ('wealth','/growth/model/execution/wbs-structure','public',true,'WBS工作分解结构','static'),
  ('wealth','/growth/model/execution/woop-model','public',true,'WOOP模型','static'),
  ('wealth','/growth/model/goal/5w2h-analysis','public',true,'5W2H分析法 (/growth/model/goal/5w2h-analysis)','static'),
  ('wealth','/growth/model/goal/countdown-model','public',true,'目标倒计时模型','static'),
  ('wealth','/growth/model/goal/ogsma-management','public',true,'OGSMA目标管理','static'),
  ('wealth','/growth/model/goal/okr-management','public',true,'OKR目标管理','static'),
  ('wealth','/growth/model/goal/pdca-cycle','public',true,'PDCA循环','static'),
  ('wealth','/growth/model/goal/priority-matrix','public',true,'优先级矩阵','static'),
  ('wealth','/growth/model/goal/scoring-evaluation','public',true,'测评表打分法','static'),
  ('wealth','/growth/model/goal/smart-goals','public',true,'SMART目标法','static'),
  ('wealth','/growth/model/goal/swot-analysis','public',true,'SWOT分析法','static'),
  ('wealth','/growth/model/study/active-recall','public',true,'主动回忆法','static'),
  ('wealth','/growth/model/study/deliberate-practice','public',true,'刻意练习','static'),
  ('wealth','/growth/model/study/knowledge-graph','public',true,'知识图谱构建','static'),
  ('wealth','/growth/model/study/link','public',true,'神经元突触链接','static'),
  ('wealth','/growth/model/study/spaced-repetition','public',true,'间隔重复法','static'),
  ('wealth','/growth/model/think/first-principles','public',true,'第一性原理','static'),
  ('wealth','/growth/model/wealth/capital-model','public',true,'资本模型','static'),
  ('wealth','/growth/model/wealth/class-mobility-model','public',true,'现状分析','static'),
  ('wealth','/growth/model/wealth/compound-thinking-model','public',true,'复利思维模型 (/growth/model/wealth/compound-thinking-model)','static'),
  ('wealth','/growth/model/wealth/resource-inventory-model','public',true,'资源盘思维模型','static'),
  ('wealth','/growth/model/wealth/wealth-accumulation-model','public',true,'财富累积模型','static'),
  ('wealth','/growth/model/wealth/wealth-funnel-model','public',true,'财富漏斗模型','static'),
  ('wealth','/growth/video-marketing/categories/[categoryId]','public',true,'分类不存在','detail'),
  ('wealth','/growth/video-marketing/steps/[stepId]','public',true,'步骤不存在','detail'),
  ('wealth','/growth/video-marketing/strategies/[id]','public',true,'策略不存在','detail'),
  ('wealth','/growth/xmt/pt/[platform]','public',true,'列表页 /growth/xmt/pt/[platform]','list'),
  ('guoxue','/gx/dx/bo/cezi','public',true,'cezi','static'),
  ('guoxue','/gx/dx/bo/daliuren','public',true,'大六壬 · 交互式学习','static'),
  ('guoxue','/gx/dx/bo/dayan','public',true,'大衍筮法','static'),
  ('guoxue','/gx/dx/bo/guibu','public',true,'guibu','static'),
  ('guoxue','/gx/dx/bo/liuyao','public',true,'六爻预测术','static'),
  ('guoxue','/gx/dx/bo/maqian','public',true,'马前课','static'),
  ('guoxue','/gx/dx/bo/meihua','public',true,'梅花易数','static'),
  ('guoxue','/gx/dx/bo/qimen','public',true,'奇门遁甲','static'),
  ('guoxue','/gx/dx/bo/taiyi','public',true,'太乙神数','static'),
  ('guoxue','/gx/dx/bo/xiaoliuren','public',true,'小六壬','static'),
  ('guoxue','/gx/dx/bo/zeri','public',true,'zeri','static'),
  ('guoxue','/gx/dx/ming/bazi','public',true,'子平八字','static'),
  ('guoxue','/gx/dx/ming/chenggu','public',true,'称骨术','static'),
  ('guoxue','/gx/dx/ming/guolaoxingzong','public',true,'果老星宗','static'),
  ('guoxue','/gx/dx/ming/tiebanshenshu','public',true,'铁板神数','static'),
  ('guoxue','/gx/dx/ming/wudashenshu','public',true,'五大神数','static'),
  ('guoxue','/gx/dx/ming/xingming','public',true,'姓名学','static'),
  ('guoxue','/gx/dx/ming/xingxiang','public',true,'星相学','static'),
  ('guoxue','/gx/dx/ming/ziwei','public',true,'紫微斗数','static'),
  ('guoxue','/gx/dx/shan/danding','public',true,'danding','static'),
  ('guoxue','/gx/dx/shan/fangzhong','public',true,'房中术','static'),
  ('guoxue','/gx/dx/shan/fuzhou','public',true,'符咒术','static'),
  ('guoxue','/gx/dx/shan/yangsheng','public',true,'养生术','static'),
  ('guoxue','/gx/dx/shan/zhuji','public',true,'zhuji','static'),
  ('guoxue','/gx/dx/xiang/fengshui-yang','public',true,'阳宅风水','static'),
  ('guoxue','/gx/dx/xiang/fengshui-yin','public',true,'阴宅风水','static'),
  ('guoxue','/gx/dx/xiang/guxiang','public',true,'guxiang','static'),
  ('guoxue','/gx/dx/xiang/mianxiang','public',true,'mianxiang','static'),
  ('guoxue','/gx/dx/xiang/shengxiang','public',true,'shengxiang','static'),
  ('guoxue','/gx/dx/xiang/shouxiang','public',true,'shouxiang','static'),
  ('guoxue','/gx/dx/xiang/tixiang','public',true,'tixiang','static'),
  ('guoxue','/gx/dx/xiang/xiangzi','public',true,'xiangzi','static'),
  ('guoxue','/gx/wudu/chen/practice','public',true,'practice','static'),
  ('guoxue','/gx/wudu/tan/practice','public',true,'practice (/gx/wudu/tan/practice)','static'),
  ('wealth','/learn/session/[lessonId]/result','public',true,'详情页 /learn/session/[lessonId]/result','detail'),
  ('zhishu','/pim/choose/critical-choices/[id]','public',true,'未找到该关键选择','detail'),
  ('zhishu','/pim/model/enlightenment/test','public',true,'test','static'),
  ('zhishu','/pim/sop/[id]/edit','vip',true,'详情页 /pim/sop/[id]/edit','detail'),
  ('guoxue','/tcm/ask/report/[recordId]','public',true,'报告不存在','detail'),
  ('guoxue','/tcm/ask/templates/edit','vip',true,'edit','static'),
  ('guoxue','/tcm/ask/templates/preview','public',true,'缺少模板ID','static'),
  ('guoxue','/tcm/ask/templates/view','public',true,'缺少记录ID','static'),
  ('guoxue','/tcm/case/edit/[id]','vip',true,'详情页 /tcm/case/edit/[id]','detail'),
  ('guoxue','/tcm/disease/edit/[id]','vip',true,'详情页 /tcm/disease/edit/[id]','detail'),
  ('guoxue','/tcm/doctor/edit/[id]','vip',true,'医生不存在','detail'),
  ('guoxue','/tcm/experience/edit/[id]','vip',true,'详情页 /tcm/experience/edit/[id]','detail'),
  ('guoxue','/tcm/explain/edit/[id]','vip',true,'详情页 /tcm/explain/edit/[id]','detail'),
  ('guoxue','/tcm/point/edit/[id]','vip',true,'穴位不存在','detail'),
  ('guoxue','/tcm/recipes/edit/[id]','vip',true,'详情页 /tcm/recipes/edit/[id]','detail'),
  ('zhishu','/trading/etf/[code]/[indicator]','login',true,'分周期收益率对比','list'),
  ('zhishu','/trading/etf/chanlun/[etfCode]','login',true,'K线数','detail'),
  ('zhishu','/trading/etf/compare/[id]','login',true,'对比汇总','detail'),
  ('zhishu','/trading/etf/edit/[code]','vip',true,'详情页 /trading/etf/edit/[code]','detail'),
  ('zhishu','/trading/etf/strategy/[etfCode]','login',true,'详情页 /trading/etf/strategy/[etfCode]','detail'),
  ('zhishu','/trading/etf/test/[code]','login',true,'详情页 /trading/etf/test/[code]','detail'),
  ('zhishu','/trading/etf/v2/[code]','login',true,'详情页 /trading/etf/v2/[code]','detail'),
  ('zhishu','/trading/indicator/edit/[id]','vip',true,'详情页 /trading/indicator/edit/[id]','detail'),
  ('zhishu','/trading/investment/etf/[id]','public',true,'估值指标','detail'),
  ('zhishu','/trading/investment/fund/[id]','public',true,'加载失败 (/trading/investment/fund/[id])','detail'),
  ('zhishu','/trading/investment/index/[id]','public',true,'数据更新','detail'),
  ('zhishu','/trading/investment/stock/[id]','public',true,'公司简介','detail'),
  ('zhishu','/trading/manage/portfolio/[id]','public',true,'详情页 /trading/manage/portfolio/[id]','detail'),
  ('zhishu','/trading/manage/portfolio/square','public',true,'square','static'),
  ('zhishu','/trading/manage/position/[id]','public',true,'详情页 /trading/manage/position/[id]','detail'),
  ('zhishu','/trading/manage/position/my','public',true,'my','static'),
  ('zhishu','/trading/manage/strategy/[code]','public',true,'详情页 /trading/manage/strategy/[code]','detail'),
  ('zhishu','/trading/opinion/edit/[id]','vip',true,'详情页 /trading/opinion/edit/[id]','detail'),
  ('zhishu','/trading/study/lossMoney/[slug]','public',true,'详情页 /trading/study/lossMoney/[slug]','detail'),
  ('zhishu','/trading/study/lossMoney/life-time-line','public',true,'避坑时间轴游戏','static'),
  ('zhishu','/trading/study/lossMoney/risk-assessment','public',true,'风险画像测试','static'),
  ('zhishu','/trading/study/lossMoney/story-library','public',true,'真实故事库','static'),
  ('zhishu','/trading/study/path/kelly','public',true,'凯利公式：资金管理的黄金法则','static'),
  ('zhishu','/trading/study/property/a-stocks','vip',true,'A股概览','static'),
  ('zhishu','/trading/study/property/asset-liability','vip',true,'资产 vs. 负债 —— 先搞清楚概念','static'),
  ('zhishu','/trading/study/property/asset-overview','vip',true,'主流资产全景图 + 收益对比表','static'),
  ('zhishu','/trading/study/property/crude-oil','vip',true,'原油概览','static'),
  ('zhishu','/trading/study/property/gold','vip',true,'黄金概览','static'),
  ('zhishu','/trading/study/property/interactive-quiz','vip',true,'互动测试 —— 检验你的理解程度','static'),
  ('zhishu','/trading/study/property/liability-list','public',true,'典型负债清单 —— 别让它们偷走你的钱','static'),
  ('zhishu','/trading/study/property/nikkei','vip',true,'日经概览','static'),
  ('zhishu','/trading/study/property/quality-standards','vip',true,'优质资产长什么样？','static'),
  ('zhishu','/trading/study/property/recommendation-generator','vip',true,'个性化推荐生成器','static'),
  ('zhishu','/trading/study/property/us-stocks','vip',true,'美股概览','static'),
  ('zhishu','/trading/study/vipPath/advance','vip',true,'仓位进阶，心态平稳','static'),
  ('zhishu','/trading/study/vipPath/develop','vip',true,'策略验证，实盘落地','static'),
  ('zhishu','/trading/study/vipPath/master','vip',true,'驾驭资金，稳定系统','static'),
  ('zhishu','/trading/study/vipPath/novice','vip',true,'打好基础，建立流程','static'),
  ('zhishu','/trading/study/vipPath/stabilize','vip',true,'识别问题，追求稳定','static'),
  ('zhishu','/trading/system/tech/bollinger','public',true,'布林带教学','static'),
  ('zhishu','/trading/system/tech/cci','public',true,'CCI指标教学','static'),
  ('zhishu','/trading/system/tech/chart-patterns','public',true,'交易形态','static'),
  ('zhishu','/trading/system/tech/chip','public',true,'底部吸筹','static'),
  ('zhishu','/trading/system/tech/ema','public',true,'什么是EMA？','static'),
  ('zhishu','/trading/system/tech/kdj','public',true,'KDJ指标教学','static'),
  ('zhishu','/trading/system/tech/kline','public',true,'K线形态','static'),
  ('zhishu','/trading/system/tech/macd','public',true,'什么是MACD？','static'),
  ('zhishu','/trading/system/tech/rsi','public',true,'RSI指标教学','static'),
  ('zhishu','/trading/system/tech/volume','public',true,'量增价涨 ✅','static'),
  ('zhishu','/trading/tool/position-management/equal-amount','public',true,'equal amount','static'),
  ('zhishu','/trading/tool/position-management/fixed-ratio','public',true,'fixed ratio','static'),
  ('zhishu','/trading/tool/position-management/funnel','public',true,'funnel','static'),
  ('zhishu','/trading/tool/position-management/inverted-pyramid','public',true,'inverted pyramid','static'),
  ('zhishu','/trading/tool/position-management/kelly-formula','public',true,'kelly formula','static'),
  ('zhishu','/trading/tool/position-management/pyramid','public',true,'pyramid','static'),
  ('zhishu','/trading/tool/trade-plans/[id]','public',true,'详情页 /trading/tool/trade-plans/[id]','detail'),
  ('zhishu','/trading/tool/trade-plans/new','public',true,'新建交易计划','static'),
  ('zhishu','/trading/tool/trade-plans/public','public',true,'交易广场','static'),
  ('zhishu','/pim/model/enlightenment/test/[levelId]','public',true,'测试不存在 (/pim/model/enlightenment/test/[levelId])','detail'),
  ('zhishu','/trading/etf/[code]/strategy/[indicator]','login',true,'列表页 /trading/etf/[code]/strategy/[indicator]','list'),
  ('zhishu','/trading/etf/signal-rule/[etfCode]/[ruleCode]','login',true,'分周期收益率对比 (/trading/etf/signal-rule/[etfCode]/[ruleCode])','detail'),
  ('zhishu','/trading/investment/etf/[id]/indicator','public',true,'详情页 /trading/investment/etf/[id]/indicator','detail'),
  ('zhishu','/trading/investment/fund/edit/[id]','vip',true,'基金不存在','detail'),
  ('zhishu','/trading/investment/stock/edit/[id]','vip',true,'详情页 /trading/investment/stock/edit/[id]','detail'),
  ('zhishu','/trading/manage/portfolio/edit/[id]','vip',true,'详情页 /trading/manage/portfolio/edit/[id]','detail'),
  ('zhishu','/trading/manage/position/institution/[id]','public',true,'详情页 /trading/manage/position/institution/[id]','detail'),
  ('zhishu','/trading/manage/position/master/[id]','public',true,'详情页 /trading/manage/position/master/[id]','detail'),
  ('zhishu','/trading/manage/position/user/[id]','public',true,'详情页 /trading/manage/position/user/[id]','detail'),
  ('zhishu','/trading/manage/position/user/me','public',true,'me','static'),
  ('zhishu','/trading/manage/strategy/edit/[id]','vip',true,'详情页 /trading/manage/strategy/edit/[id]','detail'),
  ('zhishu','/trading/study/property/gold/channels','public',true,'黄金投资渠道对比','static'),
  ('zhishu','/trading/study/property/gold/history','public',true,'黄金历史走势全景图','static'),
  ('zhishu','/trading/study/property/gold/quiz','public',true,'黄金知识测验','static'),
  ('zhishu','/trading/study/property/gold/resources','public',true,'黄金学习资源','static'),
  ('zhishu','/trading/study/property/gold/supply-demand','public',true,'黄金供需关系分析','static'),
  ('zhishu','/trading/study/property/gold/timing','public',true,'黄金投资时机预测','static'),
  ('zhishu','/trading/system/tech/macd/test','public',true,'MACD 多头空头市场识别测试','static'),
  ('zhishu','/trading/tool/trade-plans/[id]/edit','vip',true,'详情页 /trading/tool/trade-plans/[id]/edit','detail'),
  ('zhishu','/trading/etf/analysis/[etfCode]/[type]/[id]','login',true,'列表页 /trading/etf/analysis/[etfCode]/[type]/[id]','list'),
  ('zhishu','/x/creators/cases','public',true,'案例','static'),
  ('zhishu','/x/[id]','public',true,'x账号','detail'),
  ('zhishu','/howToAsk','public',false,'提问智慧','static'),
  ('zhishu','/pim/goods','login',true,'物品台账','static'),
  ('zhishu','/pim/goods/new','login',true,'新增物品','static'),
  ('zhishu','/pim/goods/[id]/edit','login',true,'编辑物品','detail'),
  ('zhishu','/trading/study/property/nasdaq','vip',true,'纳指100概览','static'),
  ('zhishu','/trading/study/property/bitcoin','vip',true,'比特币概览','static'),
  ('zhishu','/trading/study/property/dollar-fund','vip',true,'美元基金概览','static'),
  ('zhishu','/trading/study/property/hk-dividend','vip',true,'港股红利概览','static'),
  ('zhishu','/cms/books','public',true,'图书','static'),
  ('zhishu','/cms/people','public',true,'人员','static'),
  ('zhishu','/x/my/queue','login',true,'我的待发','static'),
  ('guoxue','/gx/stratagems','public',true,'36计','static'),
  ('zhishu','/ai/tsc','public',false,'提示词','static'),
  ('guoxue','/gx/dx','public',true,'易学','static'),
  ('zhishu','/fortune/deflation-coping','vip',true,'应对通胀的未来8年财富指数','static'),
  ('guoxue','/gx/dx/yi','public',true,'中医1','static'),
  ('zhishu','/x/my/ideas','login',true,'我的灵感','static'),
  ('guoxue','/tcm/ask/dangers','public',true,'这些"热心"建议正在害命','static'),
  ('zhishu','/x/creators','public',true,'创作方法论','static'),
  ('zhishu','/x','public',true,'X 观测台','static'),
  ('zhishu','/x/home','vip',true,'我的时间线','static'),
  ('zhishu','/x/my','vip',true,'我的观测','static'),
  ('zhishu','/x/my/bench','vip',true,'我的观测 · 标杆账号','static'),
  ('zhishu','/x/my/benchpost','vip',true,'我的观测 · 标杆帖子','static'),
  ('zhishu','/x/my/following','vip',true,'我的观测 · 已关注','static'),
  ('zhishu','/x/my/block','vip',true,'我的观测 · 黑名单','static'),
  ('zhishu','/x/[handle]','public',true,'账号页 /x/[handle]','detail'),
  ('zhishu','/x/[handle]/status/[id]','public',true,'帖详情页 /x/[handle]/status/[id]','detail'),
  ('zhishu','/resources','public',true,'资源','static'),
  ('wealth','/growth/model/decision/six-decision-model','public',true,'决策6模型','static'),
  ('zhishu','/compare/album/[id]','public',true,'推荐详情','detail'),
  ('zhishu','/cms/benchmark','public',true,'标杆账号','list'),
  ('zhishu','/x/creators/info','public',true,'信息库','static'),
  ('zhishu','/compare/table/[id]/edit','public',true,'列表编辑','detail'),
  ('wealth','/growth/choose','public',true,'决策的艺术','static'),
  ('zhishu','/fortune/risk','public',true,'风险管理','static'),
  ('zhishu','/fortune/passive-income','public',true,'被动收入','static'),
  ('zhishu','/fortune/assets-liabilities','login',true,'资产负债','static'),
  ('zhishu','/fortune/prediction','vip',true,'市场预测','static'),
  ('zhishu','/x/creators/sources','login',true,'信息源台账','static'),
  ('wealth','/growth/record','login',true,'成长记录','static'),
  ('wealth','/growth/affair','login',true,'事项管理','static'),
  ('wealth','/growth/time-value','public',true,'时间价值','static'),
  ('wealth','/growth/state-optimization','public',true,'状态优化','static'),
  ('wealth','/growth/personal-brand','public',true,'个人品牌','static'),
  ('wealth','/growth/path','public',true,'成长路径','static'),
  ('wealth','/growth/networking-masters','public',true,'人脉大师','static'),
  ('wealth','/growth/champion-strategy','public',true,'冠军策略','static'),
  ('wealth','/growth/team-building','public',true,'团队建设','static'),
  ('wealth','/growth/mentor-luck','public',true,'贵人运','static'),
  ('wealth','/growth/learning-acceleration','public',true,'学习加速','static'),
  ('wealth','/growth/expression','public',true,'表达能力','static'),
  ('wealth','/growth/qs','public',true,'情商管理','static'),
  ('wealth','/growth/self','public',true,'自我认知','static'),
  ('wealth','/growth/human-nature','public',true,'人性洞察','static'),
  ('wealth','/growth/asset-20','public',true,'20个资产','static'),
  ('wealth','/growth/cognitive-gap','public',true,'认知差距','static'),
  ('wealth','/growth/enlightenment','public',true,'开悟测试','static'),
  ('wealth','/growth/metacognition','public',true,'元认知','static'),
  ('wealth','/growth/infodiet','public',true,'信息节食','static'),
  ('wealth','/growth/microHabits','public',true,'微习惯','static'),
  ('wealth','/growth/plans','login',true,'计划管理','static'),
  ('wealth','/growth/video-marketing','public',true,'视频营销','static'),
  ('wealth','/growth/principles','public',true,'原则体系','static'),
  ('wealth','/growth/xmt','public',true,'新媒体','static'),
  ('wealth','/growth/write','public',true,'写作','static'),
  ('wealth','/growth/model','public',true,'思维模型','static'),
  ('wealth','/growth/yxfz','public',true,'核心法则','static'),
  ('wealth','/growth/criticalChoices','public',true,'关键选择','static'),
  ('guoxue','/gx/wudu','public',true,'五毒心','static'),
  ('guoxue','/gx/wylq','public',true,'物以类聚','static'),
  ('guoxue','/gx/sz','public',true,'孙子兵法','static'),
  ('guoxue','/gx/ru','public',true,'儒家','static'),
  ('guoxue','/gx/dx/bg','public',true,'八卦','static'),
  ('guoxue','/gx/dx/64gua','public',true,'64卦','static'),
  ('guoxue','/gx/dx/wx','public',true,'五行','static'),
  ('guoxue','/gx/dx/sx','public',true,'生肖','static'),
  ('guoxue','/gx/dx/yy','public',true,'阴阳','static'),
  ('guoxue','/gx/dx/tgdz','public',true,'天干地支','static'),
  ('guoxue','/gx/dx/ming','public',true,'命理','static'),
  ('guoxue','/gx/dx/xiang','public',true,'相术','static'),
  ('guoxue','/gx/dx/shan','public',true,'山术','static'),
  ('guoxue','/gx/dx/bo','public',true,'卜术','static'),
  ('wealth','/growth/model/study/learning-pyramid','public',true,'学习金字塔','static'),
  ('guoxue','/gx/dx/bo/jqg','public',true,'金钱卦','static'),
  ('zhishu','/trading/tool/salary-plan','public',true,'计算工具','static'),
  ('zhishu','/cms/benchmark/[id]','public',true,'对标详情页','detail'),
  ('guoxue','/tcm/recipes','public',true,'方剂','static'),
  ('wealth','/growth/model/wealth/business-map','public',true,'个人商业画布','static'),
  ('zhishu','/x/[id]/status/[id]','public',true,'x帖子','detail'),
  ('guoxue','/tcm/cases','public',true,'医案','static'),
  ('zhishu','/mf','public',true,'魔方','static'),
  ('zhishu','/search','public',true,'搜索','static'),
  ('zhishu','/term','public',true,'术语','static'),
  ('zhishu','/user/login','public',true,'登录','static'),
  ('zhishu','/pim/accounts','login',true,'账户管理','static'),
  ('zhishu','/pim/bills','login',true,'账单管理','static'),
  ('zhishu','/pim/habit','login',true,'习惯管理','static'),
  ('zhishu','/pim/events','login',true,'事件管理','static'),
  ('zhishu','/pick','public',true,'挑选','static'),
  ('zhishu','/shop/goods','public',true,'商品','static'),
  ('zhishu','/vip','public',true,'VIP','static'),
  ('zhishu','/user/profile','login',true,'个人中心','static'),
  ('zhishu','/chat','login',true,'聊天系统','static'),
  ('zhishu','/user/contribute','login',true,'内容贡献','static'),
  ('zhishu','/cms/netsafe','vip',true,'网络安全自测','static'),
  ('zhishu','/admin','admin',true,'管理中心','static'),
  ('zhishu','/admin/chat','admin',true,'聊天管理','static'),
  ('zhishu','/admin/contribute','admin',true,'贡献管理','static'),
  ('zhishu','/admin/page','admin',true,'页面管理','static'),
  ('zhishu','/ai','public',true,'AI助手','static'),
  ('zhishu','/','public',true,'首页','static'),
  ('wealth','/growth/dfsqs','public',true,'道法术器势','static'),
  ('wealth','/growth/model/study/feynman-technique','public',true,'费曼学习法','static'),
  ('zhishu','/compare/table/[id]','public',true,'对比详情','detail'),
  ('guoxue','/tcm','public',true,'中医','static'),
  ('guoxue','/tcm/sh','public',true,'伤寒论','static'),
  ('guoxue','/tcm/hdnz','public',true,'黄帝内经','static'),
  ('guoxue','/tcm/ask','public',true,'问诊','static'),
  ('guoxue','/tcm/six-meridians-battle','public',true,'六经辨证','static'),
  ('guoxue','/tcm/six-meridians','public',true,'六经','static'),
  ('guoxue','/tcm/symptoms','public',true,'症状','static'),
  ('guoxue','/tcm/diet','public',true,'饮食','static'),
  ('guoxue','/tcm/institutions','public',true,'机构','static'),
  ('guoxue','/tcm/explain','public',true,'讲解','static'),
  ('guoxue','/tcm/wushu','public',true,'武术','static'),
  ('guoxue','/tcm/meridian','public',true,'经络','static'),
  ('guoxue','/tcm/point','public',true,'穴位','static'),
  ('guoxue','/tcm/doctors','public',true,'医师','static'),
  ('guoxue','/tcm/experiences','public',true,'经验','static'),
  ('guoxue','/tcm/inquiry','login',true,'问诊系统','static'),
  ('guoxue','/gx','public',false,'国学经典','static'),
  ('guoxue','/tcm/diseases','public',true,'疾病列表','static'),
  ('zhishu','/cms/bookList','public',true,'书单','static'),
  ('guoxue','/gx/fs','public',true,'最好的风水','static'),
  ('wealth','/growth/model/study','public',true,'学习方法','static'),
  ('zhishu','/x/creators/cases/[id]','public',true,'案例详情','detail')
on conflict (site, url) do update set
  permission_type = excluded.permission_type,
  is_active = excluded.is_active,
  title = excluded.title,
  page_kind = excluded.page_kind,
  updated_at = now();

-- ── migrations/2026-11-17-ctx-trace.sql ──
-- mem.ctx_trace / mem.hindsight_trace / mem.v_ctx_daily / mem.gate_log.bot
-- 迁移日期：2026-11-17
-- 归属：memory-mcp（mem 库）· 需求方：用户 2026-11-17 15:5x「上下文/压缩/门控/hindsight 留痕可审计」
-- 幂等：可重复执行；表 / 列 / 索引 / 视图已存在时原样跳过
-- 回滚：见 2026-11-17-ctx-trace-rollback.sql
--
-- 说明：
--   1. 只新增 mem.ctx_trace、mem.hindsight_trace 两张表、一个视图，并给既有
--      mem.gate_log 补一列 bot（默认空串，不动历史行）；
--   2. 写入方只 insert 不 update：一条记录一次调用 / 一次事件，事后不改原文；
--   3. 上下文快照按「每次模型调用一行」存，注入块放 jsonb（name/src/chars/tokens_est），
--      不存 prompt 原文，避免把正文再抄一遍；需要原文时按 (session_id, turn, step) 回会话文件取；
--   4. day 由写入方显式给（Asia/Shanghai 日期），缺省用服务器时区兜底；
--   5. 压缩两种口径同时存：compaction.action 记 start/summary/end，
--      payload.landed 记「是否真落地」，与 usage.calls 的对账口径一致；
--   6. 回滚会丢已写入的上下文快照与 hindsight 记录；生产执行前先确认页面已下线并拿批红。

-- ---------------------------------------------------------------- ctx_trace

create table if not exists mem.ctx_trace (
  id                 bigserial primary key,
  user_id            text        not null,
  day                date        not null default ((now() at time zone 'Asia/Shanghai')::date),
  session_id         text        not null default '',
  bot                text        not null default '',
  part               integer,
  turn               integer,
  step               integer,
  model              text        not null default '',
  kind               text        not null default 'pre-call',  -- pre-call | post-call | compaction | gate | hindsight | writeback
  injected           jsonb       not null default '[]'::jsonb,  -- [{name,src,chars,tokens_est}]
  injected_chars     integer     not null default 0,
  injected_tokens    integer     not null default 0,
  history_chars      integer     not null default 0,
  history_tokens     integer     not null default 0,
  system_tokens      integer     not null default 0,
  ctx_tokens         integer     not null default 0,
  ctx_limit          integer,
  ctx_pct            numeric(6,3),
  prompt_tokens      integer,
  completion_tokens  integer,
  cache_read_tokens  bigint,
  cache_pct          numeric(6,3),
  compaction         jsonb,
  payload            jsonb       not null default '{}'::jsonb,
  latency_ms         integer,
  ok                 boolean     not null default true,
  error              text        not null default '',
  created_at         timestamptz not null default now()
);

create index if not exists ctx_trace_user_day_idx
  on mem.ctx_trace (user_id, day desc);

create index if not exists ctx_trace_session_idx
  on mem.ctx_trace (session_id, created_at desc);

create index if not exists ctx_trace_bot_day_idx
  on mem.ctx_trace (bot, day desc);

create index if not exists ctx_trace_kind_day_idx
  on mem.ctx_trace (kind, day desc);

-- ----------------------------------------------------------- hindsight_trace

create table if not exists mem.hindsight_trace (
  id           bigserial primary key,
  user_id      text        not null,
  day          date        not null default ((now() at time zone 'Asia/Shanghai')::date),
  session_id   text        not null default '',
  bot          text        not null default '',
  op           text        not null default 'query',  -- ingest | query | health
  endpoint     text        not null default '',
  req_digest   text        not null default '',       -- 请求摘要（前 200 字），不存全文
  req_chars    integer     not null default 0,
  latency_ms   integer     not null default 0,
  returned     integer     not null default 0,
  ok           boolean     not null default true,
  error        text        not null default '',
  payload      jsonb       not null default '{}'::jsonb,
  created_at   timestamptz not null default now()
);

create index if not exists hindsight_trace_user_day_idx
  on mem.hindsight_trace (user_id, day desc);

create index if not exists hindsight_trace_op_day_idx
  on mem.hindsight_trace (op, day desc);

-- --------------------------------------------------------- gate_log.bot 补列

alter table mem.gate_log
  add column if not exists bot text not null default '';

create index if not exists gate_log_bot_day_idx
  on mem.gate_log (bot, created_at desc);

-- ------------------------------------------------------------- 每日聚合视图

create or replace view mem.v_ctx_daily as
select
  t.user_id,
  t.day,
  t.bot,
  t.session_id,
  count(*) filter (where t.kind = 'pre-call')                              as calls,
  coalesce(sum(t.ctx_tokens) filter (where t.kind = 'pre-call'), 0)         as ctx_tokens_sum,
  coalesce(max(t.ctx_tokens) filter (where t.kind = 'pre-call'), 0)         as ctx_tokens_max,
  round(avg(t.ctx_pct) filter (where t.kind = 'pre-call'), 2)               as ctx_pct_avg,
  count(*) filter (where t.kind = 'compaction')                             as compaction_events,
  coalesce(sum(t.prompt_tokens), 0)                                          as prompt_tokens,
  coalesce(sum(t.completion_tokens), 0)                                       as completion_tokens,
  coalesce(sum(t.cache_read_tokens), 0)                                       as cache_read_tokens,
  coalesce(sum(t.injected_chars), 0)                                          as injected_chars
from mem.ctx_trace t
group by t.user_id, t.day, t.bot, t.session_id;

-- ── migrations/2026-11-17-token-daily-input-per-call.sql ──
-- mem.token_daily.input_per_call：按「每次模型调用」口径的输入用量
-- 迁移日期：2026-11-17 · 依据： 2026-11-17 批准（口径纠错：用户轮次=turn/start，调用=带 usage 的 assistant/message）
-- 幂等：ADD COLUMN IF NOT EXISTS；回滚见 2026-11-17-token-daily-input-per-call-rollback.sql
-- 口径：input_per_call = input_tokens / call_count，call_count 取带 usage 的 assistant/message 条数，**不是 turn 数**；
--       turn_calls 列保留原义（用户轮次），不改含义，否则历史行对不上。

alter table mem.token_daily
  add column if not exists input_per_call numeric;

comment on column mem.token_daily.input_per_call is 'input_tokens / 带 usage 的 assistant/message 条数（每次模型调用的平均 input）';

-- ── migrations/2026-11-18-gate-log-observability.sql ──
-- gate 可观测性（2026-11-18）：区分「服务端成功但客户端早走」、标出接近 10s 的危险区、
-- 并记录 gate 内部阶段耗时，供 POST /gate/stats 聚合。
--
-- 背景：客户端 10s abort 之后，ASGI 不会立刻取消在跑的请求，服务端跑完仍落一行
-- ok=true / latency_ms=12000；插件那边记的是超时失败，模型一个字没拿到。
-- 于是同一次调用出现「服务端成功、客户端失败」，按客户端视角统计必须算失败。

-- 1) 阶段耗时（毫秒），键：ingest / recall / core / assemble / log
ALTER TABLE mem.gate_log ADD COLUMN IF NOT EXISTS stage_ms jsonb;

-- 2) 客户端在服务端跑完前已断开（客户端视角 = 失败；ok 仍是服务端视角的成功）
ALTER TABLE mem.gate_log ADD COLUMN IF NOT EXISTS client_gone boolean NOT NULL DEFAULT false;

-- 3) 危险区：latency_ms >= 9500（客户端 10s 超时前沿）
ALTER TABLE mem.gate_log ADD COLUMN IF NOT EXISTS slow boolean NOT NULL DEFAULT false;

-- 4) 聚合端点按时间窗查，补一个 created_at 倒序索引（现有 2738 行，重建成本可忽略）
CREATE INDEX IF NOT EXISTS gate_log_created_at_idx ON mem.gate_log (created_at DESC);

-- +goose Down
DROP INDEX IF EXISTS mem.gate_log_created_at_idx;
ALTER TABLE mem.gate_log DROP COLUMN IF EXISTS slow;
ALTER TABLE mem.gate_log DROP COLUMN IF EXISTS client_gone;
ALTER TABLE mem.gate_log DROP COLUMN IF EXISTS stage_ms;

-- ── migrations/2026-11-20-gate-log-recall-mode.sql ──
-- mem.gate_log 加 recall_mode 列：回写闸门（L3 抽取回写检查）的判定依据
-- 迁移日期：2026-11-20
-- 归属：memory-mcp（mem 库）
-- 幂等：可重复执行；列 / 索引已存在时原样跳过
-- 回滚：见 2026-11-20-gate-log-recall-mode-rollback.sql
--
-- 背景（docs/MEMORY-FLYWHEEL.md「下一轮」第 2 条落地）：
--   gate 每轮都记日志，但没记本轮召回模式（structured / conversation_fallback / rules_only / empty），
--   导致"哪一轮用了会话兜底、之后有没有把结论写回 decision/rule"没法从库里判定。
--   本次加一列 recall_mode + 一个部分索引：
--   1. recall_mode text —— 与 gate 返回体里的 recall_mode 同名同义，best-effort，老行（迁移前的）为 NULL；
--   2. gate_log_fallback_idx —— 只索引 fallback 行，_stale_writeback 查"最近一次未沉淀的兜底轮"走它。

alter table mem.gate_log add column if not exists recall_mode text;

create index if not exists gate_log_fallback_idx
  on mem.gate_log (user_id, created_at desc)
  where recall_mode = 'conversation_fallback' and ok;

-- ── migrations/2026-11-28-task-board.sql ──
-- mem.task_board / mem.task_event
-- 迁移日期：2026-11-28
-- 归属：memory-mcp（mem 库）· 需求方：用户 2026-11-28「审计整改拆成最小点卡片，四栏看板显示在 41013 面板，状态写回记忆」
-- 批红：用户 2026-11-28 四项批红之①（见 cloud/owner/pending/20261128-4d93d0ea.md）：
--       准许在**现有 mem 库**新建 mem.task_board（带 -rollback.sql）+ 3 个 /console/api/tasks* 端点；
--       不复用 mem.task（外部定时任务注册表）、mem.queue_item（摄取队列）、mem.todo（0 行，真待办在远程 growth.time_entry）。
-- 幂等：可重复执行；表 / 索引存在时原样跳过，已灌的种子行不重复插。
-- 回滚：见 2026-11-28-task-board-rollback.sql。回滚会丢掉看板卡片与卡片操作留痕，
--       卡片正文在记忆库（mem.doc）和 audit-20261128/05-整改工单.md 里都有一份，回滚不丢信息。
--
-- 口径（用户 2026-11-28 定）：
--   1. 四栏固定 running(运行中) / waiting(等你处理) / attention(需要关注) / done(完成)；
--      plan(计划) 是右上角「添加计划」的落点，不算第五栏，前端单独显示成一条横条；
--   2. done 用 done_at 支持「过去 7 天」筛选；attention 一直留到用户处理或关闭，不自动过期；
--   3. 卡片是最小点：一张卡一件事，wo 列写它属于哪张工单（WO-A1…），batch 列写批次 A–F；
--   4. 只存卡片本身，不复制正文全文；详情里放一句话目标 + 出处 anchor，需要细节回审计报告读；
--   5. 不存任何凭据：token / DSN / 口令不进列、不进 payload，只写「位置 + 类型 + 已脱敏」；
--   6. 写入方走 /console/api/tasks*（写端点带 x-review-token），每次写都往 mem.task_event 落一行审计；
--      console 路径历史上不写 logs/auth-events.jsonl，所以操作留痕只能落库，这一张表就是为此存在。

-- ---------------------------------------------------------------- 看板卡片

create table if not exists mem.task_board (
  id             bigserial primary key,
  user_id        text        not null default 'owner',
  card_key       text        not null,                      -- 稳定业务键，种子幂等与跨工具对账用
  kind           text        not null default 'task',       -- task(工单卡) | plan(用户的想法)
  title          text        not null,
  detail         text        not null default '',           -- 一句话目标 / 这一步具体做什么
  batch          text        not null default '',           -- A 暴露面 B 发布 C 注入 D 入口 E 数据 F 记忆本体 board 看板自身
  wo             text        not null default '',           -- WO-A1 …，非工单卡为空
  source         text        not null default '',           -- 出处：audit-20261128 / session
  anchor         text        not null default '',           -- 文件:行号 或 记忆条目 id，不含凭据
  col            text        not null default 'running',    -- running | waiting | attention | done | plan
  blocked_reason text        not null default '',           -- 为什么停在「等你处理 / 需要关注」
  owner          text        not null default 'ai',         -- 这一步谁能动：owner(用户) | ai
  order_idx      integer     not null default 0,            -- 栏内顺序，小的在前；缺省用 id
  done_at        timestamptz,                               -- 进 done 的时间；离开 done 置空
  closed         boolean     not null default false,        -- 用户关闭（作废靠 closed，不靠删除）
  payload        jsonb       not null default '{}'::jsonb,  -- 验收口径 / 回滚点等补充，不存凭据
  created_by     text        not null default '',           -- 哪个工具建的：seed | page | mcp
  updated_by     text        not null default '',
  created_at     timestamptz not null default now(),
  updated_at     timestamptz not null default now(),
  constraint task_board_col_ck check (col in ('running','waiting','attention','done','plan')),
  constraint task_board_kind_ck check (kind in ('task','plan'))
);

create unique index if not exists task_board_card_key_ux
  on mem.task_board (user_id, card_key);

create index if not exists task_board_col_order_idx
  on mem.task_board (user_id, col, order_idx, id);

create index if not exists task_board_wo_idx
  on mem.task_board (wo, card_key);

create index if not exists task_board_done_idx
  on mem.task_board (user_id, done_at desc);

-- ------------------------------------------------------------ 卡片操作留痕

create table if not exists mem.task_event (
  id          bigserial primary key,
  user_id     text        not null default 'owner',
  card_id     bigint,
  card_key    text        not null default '',
  action      text        not null,                        -- create | move | plan | close | auth_fail
  from_col    text        not null default '',
  to_col      text        not null default '',
  actor       text        not null default '',             -- seed | page | mcp（谁动的，不含凭据）
  note        text        not null default '',
  ok          boolean     not null default true,
  error       text        not null default '',
  payload     jsonb       not null default '{}'::jsonb,
  created_at  timestamptz not null default now()
);

create index if not exists task_event_card_idx
  on mem.task_event (card_id, created_at desc);

create index if not exists task_event_day_idx
  on mem.task_event ((created_at at time zone 'Asia/Shanghai') desc);

create index if not exists task_event_action_idx
  on mem.task_event (action, created_at desc);

-- ------------------------------------------------------------------ 看板视图
-- 栏位计数 + 最老未决时长：页头徽标和体检（待审超 24h 那条）都读这个，不在 SQL 里各算各的。

create or replace view mem.v_task_board_col as
select
  user_id,
  col,
  count(*)                                              as cards,
  count(*) filter (where closed)                        as closed,
  min(created_at) filter (where not closed)             as oldest_at,
  max(updated_at)                                       as last_touched
from mem.task_board
group by user_id, col;

-- ── migrations/2026-11-29-ask.sql ──
-- 2026-11-29 决策请示台账：用户在看板「等你处理」直接选 A/B/C/D 或写批注，点确认即入库；AI 侧可查可接盘
-- 执行：docker exec -i zhishu-mem-pg psql -U postgres -d mem < migrations/2026-11-29-ask.sql
-- 口径：请示正文必须是五段式（标题/描述/选项/选项优缺点/客观推荐），一条只有一条待决；
--       超时只挂起（deferred），删数据/花钱/改行为这类高风险项永不自动执行。


create table if not exists mem.ask (
  id bigserial primary key,
  user_id text not null default 'owner',
  ask_key text not null unique,                          -- ask-20261129-xxxx
  title text not null,                                   -- 决策标题（通俗，一句话）
  body text not null default '',                         -- 决策描述（来龙去脉，大白话）
  options jsonb not null default '[]'::jsonb,            -- [{key,label,desc,pros,cons}]
  recommend text not null default '',                    -- 客观推荐选项 + 理由
  priority integer not null default 50,                  -- ROI 排序，大的先发
  source text not null default '',
  anchor text not null default '',
  status text not null default 'pending',                -- pending|answered|deferred|cancelled|expired
  answer_key text not null default '',                   -- 用户选的 A/B/C/D
  answer_note text not null default '',                  -- 用户批注
  answered_by text not null default '',                  -- page | mcp:<key>
  answered_at timestamptz,
  card_id bigint,                                        -- 关联的看板卡
  due_at timestamptz not null default now() + interval '10 minutes',   -- 超时线：到点 AI 转做不需决策的事
  deferred_until timestamptz,                            -- 挂起到什么时候再提
  ai_read_at timestamptz,                                -- AI 已接收盘的标记
  result jsonb not null default '{}'::jsonb,             -- 入库回执（记忆条目 id 等）
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

alter table mem.ask drop constraint if exists ask_status_check;
alter table mem.ask add constraint ask_status_check
  check (status in ('pending','answered','deferred','cancelled','expired'));

create index if not exists ask_status_idx on mem.ask (status, priority desc, created_at);
create index if not exists ask_card_idx on mem.ask (card_id);

-- 看板卡片多一种类型：请示卡（固定在「等你处理」，用户拍完自动进「完成」）
alter table mem.task_board drop constraint if exists task_board_kind_ck;
alter table mem.task_board add constraint task_board_kind_ck check (kind in ('task','plan','ask'));

-- ── migrations/2026-11-29-doc-version.sql ──
-- mem.supersede / mem.doc_version / mem.doc_current
-- 迁移日期：2026-11-29
-- 归属：memory-mcp（mem 库）· 需求方：用户 2026-11-29「记忆写回要做版本管理：以后查询先查最新，
--       历史版本也要查得到、能过滤；选 B 档（显式 supersedes 登记，不做全局强制）」
-- 方案与取证：docs/ops/version-scheme-20261129.md（mem.doc 4642 篇 / 标题完全重复 27 组 /
--       旧条被接替的登记只有 16 条）· 提案 cloud/owner/pending/20261129-ed820203.md
-- 幂等：可重复执行；表 / 视图 / 索引存在时原样跳过，投影行按主键 upsert，不重复插。
-- 回滚：见 2026-11-29-doc-version-rollback.sql。回滚只丢这两张投影表和一个视图，
--       数据源 supersede.jsonl / doc_history.jsonl 一条不丢，重跑投影即可复原。
--
-- 口径（用户 2026-11-29 定，写在这里是因为它决定了读侧默认行为）：
--   1. **默认只出最新**：检索默认不返回被 supersede 的旧条（沿用 app/visibility.py 那套，
--      本来就只隐藏不删除），命中项额外带 is_current / superseded_by / newer 三个字段，
--      让 AI 知道「后面还有更新的」，先查最新再动手；
--   2. **历史要查得到**：显式 include_history=true 才把旧条放回来，列表面板同一个开关；
--   3. **不静默删内容**：本迁移不新增任何自动判定。同一标题谁算最新，由 supersede 登记说话
--      （tools/version_triage.py 只出候选清单，用户确认后才登记），视图里的 ver_n / is_latest
--      是提示字段，不参与检索过滤；
--   4. **到期复审**：mem.doc_version.review_on 记「这条什么时候要复审」，夜间巡检列出到期项；
--   5. 不存凭据：这几张表只有路径、事件、日期、 actor，没有任何 key / token / 口令。

-- ---------------------------------------------------------------- 接替关系（投影）
-- 数据源 data/audit/supersede.jsonl（app/supersede.py 写的，append-only，幂等）。
-- 读侧仍走 app/visibility.py（它读 JSONL）；这张表是给 SQL 侧 JOIN 与面板显示用的，
-- 两边同源，投影可重跑，不产生第二份事实。

create table if not exists mem.supersede (
  superseded_id text primary key,                    -- 被接替的旧条（mem.doc.path）
  user_id       text        not null default 'owner',
  by_id         text        not null default '',     -- 接替它的新条
  reason        text        not null default '',
  actor         text        not null default '',     -- user | ai | admin
  ts            text        not null default '',     -- JSONL 里的原时间串，投影不改写
  source        text        not null default '',     -- 出处，不含凭据
  projected_at  timestamptz not null default now()   -- 这次投影的时间
);

comment on table mem.supersede is
  '接替关系投影：数据源 supersede.jsonl，只隐藏不删除（2026-11-29 版本管理 B 档）';

create index if not exists supersede_user_idx
  on mem.supersede (user_id, superseded_id);

-- ---------------------------------------------------------------- 版本链与复审到期
-- 数据源：doc_history.jsonl 里 event in (update, supersede)（实测 25 行）
--       + remember 显式登记的新行（event = register）。

create table if not exists mem.doc_version (
  id          bigserial primary key,
  user_id     text        not null default 'owner',
  new_id      text        not null,                  -- 新版（mem.doc.path）
  old_id      text        not null default '',       -- 被接替的旧版；首版为空
  event       text        not null default 'register',
  title       text        not null default '',
  kind        text        not null default '',
  at          timestamptz,                           -- 该版本产生时间（取 JSONL 的 ts / 本次写入时间）
  review_on   date,                                  -- 到期复审日；空=不需要定期复审
  actor       text        not null default '',
  source      text        not null default '',
  note        text        not null default '',
  projected_at timestamptz not null default now(),
  constraint doc_version_event_ck check (event in ('update','supersede','register','rollback')),
  constraint doc_version_pair_ck  check (old_id = '' or old_id <> new_id)
);

comment on table mem.doc_version is
  '版本链 + 到期复审投影：数据源 doc_history.jsonl 与 remember 显式登记（2026-11-29）';

create unique index if not exists doc_version_pair_uk
  on mem.doc_version (user_id, new_id, event, old_id);
create index if not exists doc_version_new_idx
  on mem.doc_version (user_id, new_id);
create index if not exists doc_version_review_idx
  on mem.doc_version (review_on) where review_on is not null;

-- ---------------------------------------------------------------- 当前版视图
-- 一条文档的「当前版」= 没被 supersede 登记接替；
-- ver_n / is_latest 按「同用户 + 同标题（去空格转小写）」算，只用于列表折叠与提示，
-- **不参与检索过滤**：同一标题的旧条可能是当时有效的结论，隐藏它要用户确认，不能靠猜。

create or replace view mem.doc_current as
with g as (
  select d.user_id,
         d.path,
         d.kind,
         d.title,
         d.updated_at,
         count(*)        over w as ver_n,
         max(d.updated_at) over w as latest_at
  from mem.doc d
  window w as (partition by d.user_id, lower(trim(coalesce(d.title, ''))))
)
select g.user_id,
       g.path,
       g.kind,
       g.title,
       g.updated_at,
       (s.superseded_id is null)      as is_current,
       s.by_id                        as superseded_by,
       g.ver_n,
       (g.updated_at = g.latest_at)   as is_latest,
       v.review_on                    as review_on,
       v.old_id                       as prev_id
from g
left join mem.supersede s on s.superseded_id = g.path and s.user_id = g.user_id
left join lateral (
  select dv.review_on, dv.old_id
  from mem.doc_version dv
  where dv.user_id = g.user_id and dv.new_id = g.path
  order by dv.id desc
  limit 1
) v on true;

comment on view mem.doc_current is
  '每条文档是否当前版 + 同标题版本数 + 复审到期日（2026-11-29 版本管理 B 档）';

-- 版本标记和「同标题有几篇」都按 (user_id, 归一标题) 匹配。mem.doc 没有这个表达式索引时，
-- 每次检索都要顺扫整表：现在 4643 行几百毫秒能忍，涨到几万篇就是检索头上的一笔固定税负，
-- 所以随本迁移一起建（app/doc_version.py:_flag_index 兜底，代码与迁移同一口径）。
create index if not exists doc_user_title_idx
  on mem.doc (user_id, lower(trim(coalesce(title, ''))));

-- ── migrations/2026-11-29-preset-visibility.sql ──
-- 2026-11-29 预设在线化：mem.doc 加可见性列，公开预设随 init.sql 分发
-- 执行：docker exec -i zhishu-mem-pg psql -U postgres -d mem < migrations/2026-11-29-preset-visibility.sql


alter table mem.doc add column if not exists visibility text not null default 'personal';
alter table mem.doc drop constraint if exists doc_visibility_check;
alter table mem.doc add constraint doc_visibility_check check (visibility in ('public','personal'));

create index if not exists doc_visibility_idx on mem.doc (visibility, kind, updated_at desc);

-- 预设本体注册表：哪些 key 属于系统预设（在线管理入口用）
create table if not exists mem.preset_registry (
  key text primary key,
  kind text not null default 'doc',          -- doc | prompt_template | prompt_library
  ref text not null,                          -- doc path 或模板 key
  group_name text not null default 'general',-- flow | template | pack | prompt | rule
  enabled boolean not null default true,
  note text not null default '',
  updated_at timestamptz not null default now()
);

-- ── migrations/2026-11-30-board-taxonomy-m1.sql ──
-- 看板二维分类 M1（2026-11-30）：gate / ask_key / accept_criteria / accept_result + col='review'
--
-- 来龙去脉（底稿 docs/ops/board-taxonomy-20261129.md，用户 2026-11-29 拍板 ask-2b370c4288 = A 分步做）：
-- 看板只有「谁做」一栏（owner），没有「等人做什么动作」一栏，于是拍板 / 授权 / 验收 / 知会
-- 全被压成同一个状态 col='waiting' + owner='owner' + 一句 blocked_reason 文案。
-- 本迁移只加列与放行栏位取值，不动任何一行数据：旧行 gate 一律默认 'none'。
-- 数据迁移（25 张 WO 工单归 6 批）是 M2，走 tools/retax_board.py --dry-run → 认 → --apply。
--
-- 执行（幂等，可重复跑）：
--   本地库：python tools/apply_board_m1.py
--   线上库：python tools/apply_board_m1.py --online     （用户下指令后）


-- 1) gate：在等人做什么动作。none 没人等 / decide 拍板 / approve 授权 / accept 验收 / info 知会
--    顺序：先建列（带默认 none），再加 check——反序会报 column "gate" does not exist
alter table mem.task_board add column if not exists gate text not null default 'none';
alter table mem.task_board drop constraint if exists task_board_gate_check;
alter table mem.task_board add constraint task_board_gate_check
    check (gate in ('none','decide','approve','accept','info'));
comment on column mem.task_board.gate is
  '2026-11-30 M1：在等人做什么动作——none 没人等 / decide 拍板 / approve 授权 / accept 验收 / info 知会';

-- 2) ask_key：关联 mem.ask 台账（拍板与授权共用同一条请示）
alter table mem.task_board add column if not exists ask_key text;
comment on column mem.task_board.ask_key is
  '2026-11-30 M1：关联的请示台账键（mem.ask.ask_key）；blocked_reason 从此只写「等哪条请示」';

-- 3) accept_criteria / accept_result：验收标准与勾验结论
alter table mem.task_board add column if not exists accept_criteria jsonb not null default '[]'::jsonb;
alter table mem.task_board add column if not exists accept_result jsonb;
comment on column mem.task_board.accept_criteria is
  '2026-11-30 M1：验收标准清单（AI 侧 kind=task 进 running 必填，写入侧卡）';
comment on column mem.task_board.accept_result is
  '2026-11-30 M1：勾验结论 {verdict:"pass"/"reject", note, by, at}';

-- 4) col 放行 'review'「待验收」（旧 check 约束若存在则替换）
alter table mem.task_board drop constraint if exists task_board_col_check;
alter table mem.task_board add constraint task_board_col_check
    check (col in ('running','waiting','attention','done','plan','review'));

-- 5) 老索引不含 gate；M4 巡检要按 gate 计数，补一个部分索引（只建非 none 的，量小）
create index if not exists task_board_gate_pending
    on mem.task_board (user_id, gate, col)
    where gate <> 'none';


-- 复核（跑完自查）
select 'gate 列' as item, count(*) as n
  from information_schema.columns
 where table_schema = 'mem' and table_name = 'task_board'
   and column_name in ('gate','ask_key','accept_criteria','accept_result')
union all
select '旧行 gate 全默认 none', count(*) from mem.task_board where gate = 'none';

-- ── migrations/2026-11-30-item-state.sql ──
-- mem.item_state 全库通用状态台账
-- 迁移日期：2026-11-30
-- 归属：memory-mcp（mem 库）· 需求方：用户 2026-11-30 拍板（七维量化评分 4.01/5）
-- 出处：docs/ops/item-state-decision-20261130.md
--       用户 2026-11-30：「选项 A，这个表作为全部通用状态和状态机以及标注表，加入全局规则，
--       比如方案淘汰的、文档过时的等」；并担心「联查麻烦 / 忘记标注」。
--
-- 边界铁律（写进 DDL，不只写文档）：
--   本表只记**流程账**——这条素材处理到哪一步、产出指向哪、为什么跳过。
--   **不抄** task_board.col / queue_item.status 的业务取值；产出用 output_type+output_id
--   指过去，指过去不复制正文。防「半年后两个状态源打架」。
--
-- 幂等：可重复执行；表/索引存在时原样跳过，CHECK 用 ADD CONSTRAINT ... IF NOT EXISTS 语义。
-- 回滚：见 2026-11-30-item-state-rollback.sql。
--
-- 状态机（单向推进，允许显式回退一级，不允许跳级）：
--   conv:   new → extracted → queued → done → merged        triaged_skip(判无价值) / stale(作废) 为旁路
--   doc:    new → superseded(方案淘汰) / outdated(文档过时) / archived   ← 用户要求的全局标注
--   prompt: new → draft → deprecated
--
-- 防双源：owns_states 影子表列出「该类型归本表管的状态集」，校验脚本强制原表不再出现这些值。

-- ─────────────────────────────────────────────────────────────
-- 1. 主表
-- ─────────────────────────────────────────────────────────────
create table if not exists mem.item_state (
  subject_type text        not null,               -- conv / doc / prompt / board_card / queue_item
  subject_id   text        not null,               -- 对应表主键（统一转 text）
  state         text        not null,               -- 见下方各类型状态机
  output_type  text,                              -- task_board / idea / todo / none（产出指向）
  output_id    text,                              -- 指向产出行的 id，指过去不复制正文
  reason       text,                              -- 跳过/推进的原因，旁路状态必填
  changed_by   text        not null default 'auto',
  changed_at   timestamptz not null default now(),
  primary key (subject_type, subject_id)
);

-- 待处理清单查询：只索引活跃状态（部分索引，不随总量退化）
create index if not exists item_state_active_idx
  on mem.item_state (subject_type, state)
  where state in ('new', 'extracted', 'queued', 'draft');

-- 逾期/审计查询：按类型+时间
create index if not exists item_state_changed_idx
  on mem.item_state (subject_type, changed_at desc);

-- ─────────────────────────────────────────────────────────────
-- 2. 状态合法性约束（每类型一套，互不干扰）
-- ─────────────────────────────────────────────────────────────
do $$
begin
  if not exists (select 1 from pg_constraint where conname = 'item_state_conv_state_valid') then
    alter table mem.item_state add constraint item_state_conv_state_valid check (
      subject_type <> 'conv' or state in
        ('new','extracted','queued','done','merged','triaged_skip','stale')
    );
  end if;

  if not exists (select 1 from pg_constraint where conname = 'item_state_doc_state_valid') then
    alter table mem.item_state add constraint item_state_doc_state_valid check (
      subject_type <> 'doc' or state in
        ('new','superseded','outdated','archived')
    );
  end if;

  if not exists (select 1 from pg_constraint where conname = 'item_state_prompt_state_valid') then
    alter table mem.item_state add constraint item_state_prompt_state_valid check (
      subject_type <> 'prompt' or state in ('new','draft','deprecated')
    );
  end if;

  if not exists (select 1 from pg_constraint where conname = 'item_state_skip_requires_reason') then
    -- 旁路状态必须写原因，否则审计时看不出「为什么判它没价值」
    alter table mem.item_state add constraint item_state_skip_requires_reason check (
      state not in ('triaged_skip','stale')
      or (reason is not null and length(btrim(reason)) > 0)
    );
  end if;
end $$;

-- ─────────────────────────────────────────────────────────────
-- 3. 防双源：本表 owns_states 与原表状态列互斥
--    owns_states 里出现的取值，原表（task_board.col / queue_item.status ...）不许再用。
-- ─────────────────────────────────────────────────────────────
create table if not exists mem.item_state_boundary_guard (
  subject_type text primary key,
  owns_states  text[] not null
);

insert into mem.item_state_boundary_guard (subject_type, owns_states) values
  ('conv',        '{new,triaged_skip,extracted,queued,done,merged,stale}'),
  ('doc',         '{superseded,outdated,archived}'),
  ('prompt',      '{draft,deprecated}')
on conflict (subject_type) do update
  set owns_states = excluded.owns_states;

-- ─────────────────────────────────────────────────────────────
-- 4. 回填（关键！不做回填则每个查询都要 coalesce 兜底，回填后可去掉）
--    只插 state='new' 的占位行，不改任何既有行。已存在的不动。
-- ─────────────────────────────────────────────────────────────
--    mem.doc 主键是 path（不是 id），conv 主键是 id。
--
--    changed_at 回指素材本身的 updated_at（不是 now()）：
--    否则 8355 行全落今天，每日脚本算出的「停留天数」恒为 0，SLA 逾期永不触发，
--    等于台账没有时效。回填历史行 = 让停留天数从素材最后变更日起真实起算。
insert into mem.item_state (subject_type, subject_id, state, changed_at, changed_by)
select 'conv', id::text, 'new', coalesce(updated_at, created_at, now()), 'backfill-20261130'
from mem.conv
on conflict (subject_type, subject_id) do nothing;

insert into mem.item_state (subject_type, subject_id, state, changed_at, changed_by)
select 'doc', path, 'new', coalesce(updated_at, now()), 'backfill-20261130'
from mem.doc
on conflict (subject_type, subject_id) do nothing;

-- ── migrations/2026-11-30-session-sync.sql ──
-- Paseo / Pi 会话采集：conv 元数据列（2026-11-30）
-- 出处：docs/ops/consolidation-plan-20261129.md 第 4 步（采集适配器迁入 zhishu repo）
--       ask-96d8ed66a3（看板卡 90，用户 2026-11-30 拍板选 A）
--
-- 游标不新建表：库里已有 mem.sync_state(name, cursor, updated_at)，
-- 采集脚本按 name='pi' / 'paseo' 复用同一张表（cursor 存毫秒时间戳的字符串）。

-- Paseo 卡片要挂 provider / 底层正文会话 id / 状态，mem.conv 原本没有承载列。
-- 只加列与索引，不动既有行（既有行 meta 默认 '{}'）。
alter table mem.conv add column if not exists meta jsonb not null default '{}'::jsonb;

create index if not exists conv_meta_gin
  on mem.conv using gin (meta jsonb_path_ops);

-- ── migrations/2026-12-01-apikey-plain.sql ──
-- 2026-12-01 用户定：API key 收归页面管理 + 强制鉴权（MEM_REQUIRE_KEY=1）。
-- ① note：页面生成 key 时可写备注（用途、给哪个智能体）。
-- ② key_plain：新 key 的明文入库，供 #mcp 页眼睛按钮查看；老 key 只有哈希，查看显示「未存明文」。
-- 安全代价（已向用户说明）：明文在库里，能连库就能看 key；本服务只绑 loopback，收益大于代价。
alter table mem.api_key add column if not exists note text not null default '';
alter table mem.api_key add column if not exists key_plain text;

-- ── migrations/2026-12-01-collab-channel.sql ──
-- 2026-12-01 任务通道指派：允许任务直接指定「谁 + 哪个模型」开工
-- 例：want_ai=paseo-pi、want_model=xing4.1-preview。留空则按能力/顺序自动选。
ALTER TABLE mem.collab_task ADD COLUMN IF NOT EXISTS want_ai text NOT NULL DEFAULT '';
ALTER TABLE mem.collab_task ADD COLUMN IF NOT EXISTS want_model text NOT NULL DEFAULT '';
COMMENT ON COLUMN mem.collab_task.want_ai IS '指定承接 AI（ai_roster.id）；空=自动派单';
COMMENT ON COLUMN mem.collab_task.want_model IS '指定模型通道（llm_model.model_id）；仅记录与交接用';

-- ── migrations/2026-12-01-collab-task.sql ──
-- 2026-12-01 用户定：多 AI 协作指挥台第二批——抗卡死 + 会救援。
-- 目标：把「派单/认领/心跳/超时改派/SOS/救援」从一次性动作升级为可追踪的任务与事件流。
--
-- 两张新表（mem schema，均带 user_id，幂等）：
--   mem.collab_task  协作任务：自动主控派单的最小工作单元（含心跳与重派次数）
--   mem.collab_event 事件流：dispatch/claim/heartbeat/handoff/timeout/reassign/sos/ack/rescue/escalate
--
-- 执行前需用户批红；回滚见 2026-12-01-collab-task-rollback.sql。
-- 任务与看板的关系：parent_card 冗余指向 mem.task_board.id，双向可对照（不建外键，避免锁竞争）。

-- ── 1) 协作任务 ─────────────────────────────────────────────────────────────
create table if not exists mem.collab_task (
    id           text primary key,                         -- t-<yyyymmdd>-<rand>
    user_id      text        not null default 'owner',
    title        text        not null,
    kind         text        not null default 'task',       -- task | rescue
    capability   text        not null default '',          -- 需求能力标签，供派单匹配
    requirement  text        not null default '',
    state        text        not null default 'pending',   -- pending|dispatched|claimed|running|done|failed|reassigned|escalated|cancelled
    ai_id        text        not null default '',          -- 当前承接 AI
    attempt      integer     not null default 0,
    max_attempt  integer     not null default 2,           -- 同一任务最多改派 2 次（沿用「两次即止」铁律）
    heartbeat_at timestamptz,                              -- 最后一次心跳
    claimed_at   timestamptz,
    finished_at  timestamptz,
    fail_code    text        not null default '',          -- timeout | handoff | crash
    fail_msg     text        not null default '',
    anchor       text        not null default '',          -- 完成证据（文件:行号 / session / 命令原文）
    parent_card  text        not null default '',          -- 关联 mem.task_board.id
    created_at   timestamptz not null default now(),
    updated_at   timestamptz not null default now()
);

alter table mem.collab_task drop constraint if exists collab_task_state_ck;
alter table mem.collab_task add constraint collab_task_state_ck
    check (state in ('pending','dispatched','claimed','running','done','failed','reassigned','escalated','cancelled'));
alter table mem.collab_task drop constraint if exists collab_task_kind_ck;
alter table mem.collab_task add constraint collab_task_kind_ck
    check (kind in ('task','rescue'));

create index if not exists idx_collab_task_state on mem.collab_task (user_id, state);
create index if not exists idx_collab_task_hb on mem.collab_task (heartbeat_at);

comment on table mem.collab_task is
'2026-12-01 多AI协作：协作任务（自动主控派单/心跳/超时改派）';

-- ── 2) 事件流 ───────────────────────────────────────────────────────────────
create table if not exists mem.collab_event (
    id       bigserial primary key,
    user_id  text        not null default 'owner',
    ts       timestamptz not null default now(),
    type     text        not null,                          -- dispatch|claim|heartbeat|handoff|timeout|reassign|sos|ack|ruling|rescue_start|rescue_done|escalate|note
    from_ai  text        not null default '',
    to_ai    text        not null default '',
    task_id  text        not null default '',
    payload  jsonb       not null default '{}'::jsonb
);

alter table mem.collab_event drop constraint if exists collab_event_type_ck;
alter table mem.collab_event add constraint collab_event_type_ck
    check (type in ('dispatch','claim','heartbeat','handoff','timeout','reassign','sos','ack','ruling',
                    'rescue_start','rescue_done','escalate','note',
                    'blocked','claim_forced','dispatch_forced','timeout_skip',
                     'audit_pass','audit_conditional_pass','audit_reject','review_missing',
                     'task_update','finish','progress'));

create index if not exists idx_collab_event_ts on mem.collab_event (user_id, ts desc);
create index if not exists idx_collab_event_task on mem.collab_event (task_id);

comment on table mem.collab_event is
'2026-12-01 多AI协作：事件流（谁派的、谁接的、何时 SOS/救援/升级）';


select 'collab_task' as t, count(*) from information_schema.tables
 where table_schema='mem' and table_name='collab_task'
union all select 'collab_event', count(*) from information_schema.tables
 where table_schema='mem' and table_name='collab_event';

-- ── migrations/2026-12-01-collab.sql ──
-- 2026-12-01 用户定：多 AI 协作指挥台落地第一步。
-- 目标：把「AI 画像与优先级 / 动作黑白名单 / 系统通知」从口头约定升级为库内真源 + 面板在线维护。
--
-- 三张新表（均 mem schema，均带 user_id，全部幂等）：
--   mem.sys_message     系统通知：AI/探针/人都能写；面板打开时把未读且 modal 的弹模态框
--   mem.ai_roster       AI 工具画像：模型/优缺点/场景/是否免费/优先级顺序/健康/当前任务
--   mem.allow_deny_rule 动作黑白名单：派单器与探针在动手前查它决定 allow / deny / ask
--
-- 执行前需用户批红；回滚见 2026-12-01-collab-rollback.sql。
-- 说明：新表直接把 user_id 建进 create table（无历史数据要兼容，不走 skill.sql 的事后 add column 套路）。

-- ── 1) 系统通知 ─────────────────────────────────────────────────────────────
create table if not exists mem.sys_message (
    id          bigserial primary key,
    user_id     text        not null default 'owner',
    level       text        not null default 'info',        -- info | warn | critical
    title       text        not null,
    body        text        not null default '',
    source      text        not null default '',            -- 谁发的：catpaw / probe / paseo / owner
    active      boolean     not null default true,          -- 失效即不再展示（软删）
    modal       boolean     not null default false,         -- 打开面板是否弹模态框（重要通知才 true）
    acked       boolean     not null default false,         -- 已被确认
    acked_at    timestamptz,
    acked_by    text        not null default '',
    expires_at  timestamptz,                                -- 到期不再弹；空=长期有效
    created_at  timestamptz not null default now()
);

alter table mem.sys_message drop constraint if exists sys_message_level_ck;
alter table mem.sys_message add constraint sys_message_level_ck
    check (level in ('info','warn','critical'));

create index if not exists idx_sys_message_inbox
    on mem.sys_message (user_id, active, acked, created_at desc);
create index if not exists idx_sys_message_modal
    on mem.sys_message (user_id, active, modal, acked)
    where modal = true;

comment on table mem.sys_message is
'2026-12-01 多AI协作：系统通知（AI/探针写，面板打开弹未读 modal 消息）';

-- ── 2) AI 工具画像与优先级 ───────────────────────────────────────────────────
create table if not exists mem.ai_roster (
    id              text primary key,                       -- catpaw / workbuddy / trae-cn / paseo-pi / opencode ...
    user_id         text        not null default 'owner',
    name            text        not null,                   -- 展示名
    model           text        not null default '',       -- 当前模型
    vendor          text        not null default '',       -- 厂商/来源：meituan / local / bytedance ...
    pros            text        not null default '',       -- 优点
    cons            text        not null default '',       -- 缺点
    scenarios       text        not null default '',       -- 适合场景
    capabilities    jsonb       not null default '[]'::jsonb, -- 能力标签：["doc-batch","code","browser"]
    entrypoint      text        not null default '',       -- 调用入口：cli / daemon:port / ide
    is_free         boolean     not null default false,    -- 是否免费/本地
    is_preferred    boolean     not null default false,    -- 同等条件是否优先
    preferred_order integer     not null default 100,      -- 派单顺序，小的先用
    enabled         boolean     not null default true,     -- 停用即不参与派单
    role            text        not null default 'worker', -- worker(执行) / arbiter(可仲裁) / human(仅人工)
    health_status   text        not null default 'unknown',-- ok / degraded / down / unknown
    health_note     text        not null default '',
    last_health_at  timestamptz,
    current_task_id text        not null default '',       -- 冗余指向 mem.task_board.id，便于一屏看
    meta            jsonb       not null default '{}'::jsonb,
    created_at      timestamptz not null default now(),
    updated_at      timestamptz not null default now()
);

alter table mem.ai_roster drop constraint if exists ai_roster_role_ck;
alter table mem.ai_roster add constraint ai_roster_role_ck
    check (role in ('worker','arbiter','human'));
alter table mem.ai_roster drop constraint if exists ai_roster_health_ck;
alter table mem.ai_roster add constraint ai_roster_health_ck
    check (health_status in ('ok','degraded','down','unknown'));

create index if not exists idx_ai_roster_dispatch
    on mem.ai_roster (user_id, enabled, preferred_order);

comment on table mem.ai_roster is
'2026-12-01 多AI协作：AI 工具画像 + 派单优先级（自动主控的数据基础）';

-- 初始画像种子：本机在跑的几家，owner 可在线改。
insert into mem.ai_roster (id, name, model, vendor, pros, cons, scenarios, capabilities,
                           entrypoint, is_free, preferred_order, role, health_status)
values
 ('catpaw',   '妙手 CatPaw',      '待采集', 'meituan', '编排/文档/浏览器/automation/MCP 齐全，可调度宿主能力', '长跑需拆任务', '总指挥候选、看板、文档产出、跨工具编排', '["orchestrate","doc","browser","mcp"]', 'paw cli + MCP', false, 10, 'arbiter', 'unknown'),
 ('workbuddy','WorkBuddy',        '待采集', 'meituan', '全功能桌面 Agent，有 cli-env/connectors/审计日志', '待摸底', '独立子任务、后台长任务', '["desktop","long-task"]', 'cli(待确认)', false, 20, 'worker',  'unknown'),
 ('trae-cn',  'Trae CN',          '待采集', 'bytedance', 'IDE 内代码上下文强', '绑定 IDE', '代码修改、仓库级重构', '["code","repo"]', 'ide/plugin', true,  30, 'worker',  'unknown'),
 ('paseo-pi', 'Paseo + pi',       'swift-1.5-iq3_xxs', 'local', '本地、隐私、模型已调优(64K)', '单槽串行易堵，长上下文敏感', '文档批处理、标注、本地推理', '["doc-batch","label","local-llm"]', 'daemon 127.0.0.1:6767', true, 40, 'worker', 'ok'),
 ('opencode', 'opencode(-cli)',   '待采集', 'opencode', '终端编码 Agent，已在跑', '单进程长任务风险', '代码任务、脚本', '["code","script"]', 'cli', false, 50, 'worker', 'unknown')
on conflict (id) do nothing;

-- ── 3) 动作黑白名单 ─────────────────────────────────────────────────────────
create table if not exists mem.allow_deny_rule (
    id          bigserial primary key,
    user_id     text        not null default 'owner',
    effect      text        not null default 'deny',        -- allow(白) | deny(黑)
    scope       text        not null default 'action',      -- action | command | path | tool | domain
    pattern     text        not null,                       -- 匹配目标，如 launch-swift-fast.ps1
    match       text        not null default 'glob',        -- exact | prefix | glob | regex
    ai_id       text        not null default '',           -- 适用哪个 AI；空=全体
    reason      text        not null default '',           -- 为什么允许/禁止（给后来人和 AI 看）
    enabled     boolean     not null default true,
    created_at  timestamptz not null default now(),
    updated_at  timestamptz not null default now()
);

alter table mem.allow_deny_rule drop constraint if exists allow_deny_effect_ck;
alter table mem.allow_deny_rule add constraint allow_deny_effect_ck
    check (effect in ('allow','deny'));
alter table mem.allow_deny_rule drop constraint if exists allow_deny_scope_ck;
alter table mem.allow_deny_rule add constraint allow_deny_scope_ck
    check (scope in ('action','command','path','tool','domain'));
alter table mem.allow_deny_rule drop constraint if exists allow_deny_match_ck;
alter table mem.allow_deny_rule add constraint allow_deny_match_ck
    check (match in ('exact','prefix','glob','regex'));

create index if not exists idx_allow_deny_lookup
    on mem.allow_deny_rule (user_id, enabled, scope, effect);

comment on table mem.allow_deny_rule is
'2026-12-01 多AI协作：动作黑白名单，authorize() 在动手前判定 allow/deny/ask';

-- 默认种子（用户已定的两条边界；其余留待在线维护）：
--   恢复类动作（重启 Strata）默认自动放行；删除类一律不放行（转人工确认）。
insert into mem.allow_deny_rule (effect, scope, pattern, match, ai_id, reason) values
 ('allow', 'command', 'launch-swift-fast.ps1', 'glob', '', '用户 2026-12-01 定：Strata 恢复默认自动'),
 ('deny',  'action',  'delete',                'prefix','', '删除类动作一律先问，不自动执行')
on conflict do nothing;


-- 复核（跑完自查，输出应见 3 张表 + 5 条画像 + 2 条名单）
select 'sys_message' as t, count(*) from information_schema.tables
 where table_schema='mem' and table_name='sys_message'
union all select 'ai_roster', count(*) from information_schema.tables
 where table_schema='mem' and table_name='ai_roster'
union all select 'allow_deny_rule', count(*) from information_schema.tables
 where table_schema='mem' and table_name='allow_deny_rule';
select id, name, preferred_order, enabled from mem.ai_roster order by preferred_order;
select effect, scope, pattern, match, ai_id from mem.allow_deny_rule order by id;

-- ── migrations/2026-12-01-org-supply.sql ──
-- 2026-12-01 多 AI 组织体系 · 供应商/模型/岗位/任职 + 任务交底包（用户拍板「全部执行」）
-- 原则：ai_tool 不新建表（复用 ai_roster，仅加 tool_type/base_url）；密钥入库但全链路掩码。
-- 全部 if not exists / drop+add，可重复执行；回滚见同目录 -rollback.sql。


-- ── 1. 供应商（七牛/腾讯/阿里云/opencode…）─────────────────────────────────
CREATE TABLE IF NOT EXISTS mem.llm_vendor (
  id              text PRIMARY KEY,
  user_id         text NOT NULL DEFAULT 'owner',
  vendor_key      text NOT NULL,
  name            text NOT NULL DEFAULT '',
  base_url        text NOT NULL,
  auth_style      text NOT NULL DEFAULT 'bearer',
  api_key         text NOT NULL DEFAULT '',          -- 原文；接口/页面只回 mask
  is_free         boolean NOT NULL DEFAULT false,
  priority_order  integer NOT NULL DEFAULT 100,
  status          text NOT NULL DEFAULT 'active',
  last_sync_at    timestamptz,
  last_error      text NOT NULL DEFAULT '',
  meta            jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now(),
  UNIQUE (user_id, vendor_key)
);
ALTER TABLE mem.llm_vendor DROP CONSTRAINT IF EXISTS llm_vendor_status_ck;
ALTER TABLE mem.llm_vendor ADD CONSTRAINT llm_vendor_status_ck
  CHECK (status IN ('active','paused','error'));
COMMENT ON COLUMN mem.llm_vendor.api_key IS '明文存储（MVP），对外一律掩码，日志禁回显';
COMMENT ON COLUMN mem.llm_vendor.auth_style IS 'bearer | header';

-- ── 2. 模型（由供应商 base_url+/models 同步）──────────────────────────────
CREATE TABLE IF NOT EXISTS mem.llm_model (
  id                text PRIMARY KEY,
  user_id           text NOT NULL DEFAULT 'owner',
  vendor_id         text NOT NULL REFERENCES mem.llm_vendor(id) ON DELETE CASCADE,
  model_id          text NOT NULL,                   -- 如 qiniu/conatus-free
  label             text NOT NULL DEFAULT '',
  context_len       integer NOT NULL DEFAULT 0,
  max_output        integer NOT NULL DEFAULT 0,
  input_modalities  jsonb NOT NULL DEFAULT '["text"]'::jsonb,
  output_modalities jsonb NOT NULL DEFAULT '["text"]'::jsonb,
  is_free           boolean NOT NULL DEFAULT false,
  is_preferred      boolean NOT NULL DEFAULT false,
  priority_order    integer NOT NULL DEFAULT 100,
  enabled           boolean NOT NULL DEFAULT true,
  service_status    text NOT NULL DEFAULT '',
  description       text NOT NULL DEFAULT '',
  capabilities      jsonb NOT NULL DEFAULT '[]'::jsonb,
  synced_at         timestamptz,
  meta              jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at        timestamptz NOT NULL DEFAULT now(),
  updated_at        timestamptz NOT NULL DEFAULT now(),
  UNIQUE (user_id, vendor_id, model_id)
);
CREATE INDEX IF NOT EXISTS idx_llm_model_pick ON mem.llm_model (user_id, enabled, is_free, priority_order);
CREATE INDEX IF NOT EXISTS idx_llm_model_vendor ON mem.llm_model (vendor_id);

-- ── 3. 岗位（总裁/复盘员…）─────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS mem.org_post (
  id             text PRIMARY KEY,
  user_id        text NOT NULL DEFAULT 'owner',
  post_key       text NOT NULL,                      -- president | reviewer | ops …
  title          text NOT NULL DEFAULT '',
  description     text NOT NULL DEFAULT '',
  do_rules       text NOT NULL DEFAULT '',
  dont_rules     text NOT NULL DEFAULT '',
  rule_refs      jsonb NOT NULL DEFAULT '[]'::jsonb, -- 关联 rule/redline ids/topics
  plan_refs      jsonb NOT NULL DEFAULT '[]'::jsonb, -- 方案文档锚点
  context_pack   jsonb NOT NULL DEFAULT '{}'::jsonb, -- 常驻背景/术语/约束（0 上下文注入）
  deliverable_spec text NOT NULL DEFAULT '',         -- 产出什么算合格
  status         text NOT NULL DEFAULT 'active',
  created_at     timestamptz NOT NULL DEFAULT now(),
  updated_at     timestamptz NOT NULL DEFAULT now(),
  UNIQUE (user_id, post_key)
);
ALTER TABLE mem.org_post DROP CONSTRAINT IF EXISTS org_post_status_ck;
ALTER TABLE mem.org_post ADD CONSTRAINT org_post_status_ck
  CHECK (status IN ('active','idle','archived'));

-- ── 4. 岗位任职（换人留痕：今天 Strata+OpenCode，后天 pi…）─────────────────
CREATE TABLE IF NOT EXISTS mem.org_post_holder (
  id            bigserial PRIMARY KEY,
  user_id       text NOT NULL DEFAULT 'owner',
  post_id       text NOT NULL REFERENCES mem.org_post(id) ON DELETE CASCADE,
  roster_id     text NOT NULL DEFAULT '',            -- 由哪个 ai_roster 担任
  provider_desc text NOT NULL DEFAULT '',            -- 如 Strata:18500 + opencode-cli
  started_at    timestamptz NOT NULL DEFAULT now(),
  ended_at      timestamptz,
  switch_reason text NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_org_holder_now ON mem.org_post_holder (user_id, post_id, ended_at);
COMMENT ON TABLE mem.org_post_holder IS '现任=ended_at IS NULL；换人=旧行补 ended_at + 新行';

-- ── 5. 任务交底包（0 上下文可执行）+ 截止期 ────────────────────────────────
ALTER TABLE mem.collab_task ADD COLUMN IF NOT EXISTS brief jsonb NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE mem.collab_task ADD COLUMN IF NOT EXISTS deadline timestamptz;
COMMENT ON COLUMN mem.collab_task.brief IS '{background,constraints[],do[],dont[],acceptance[],acceptance_check,handoff_hint,review_by}';

-- ── 6. ai_roster 扩展：工具形态 + 接入地址 + 复盘角色 ───────────────────────
ALTER TABLE mem.ai_roster ADD COLUMN IF NOT EXISTS tool_type text NOT NULL DEFAULT 'agent';
ALTER TABLE mem.ai_roster ADD COLUMN IF NOT EXISTS base_url text NOT NULL DEFAULT '';
ALTER TABLE mem.ai_roster DROP CONSTRAINT IF EXISTS ai_roster_role_ck;
ALTER TABLE mem.ai_roster ADD CONSTRAINT ai_roster_role_ck
  CHECK (role IN ('worker','arbiter','human','reviewer'));

-- ── 7. 种子：两个岗位 + 初始任职（key 不落库，供应商由 tools/vendor_sync.py 灌入）──
INSERT INTO mem.org_post (id, user_id, post_key, title, description, do_rules, dont_rules, rule_refs, plan_refs, context_pack, deliverable_spec, status)
VALUES
 ('post-president','owner','president','总监（总裁）',
  '把零碎思路拆成 决策+方案+可执行小任务，对全局结果负责，不亲自做具体执行',
  '只做拆解/决策/派单/验收标准制定；产出必须能让 0 上下文的小模型直接开工',
  '不写具体代码/不做长任务；不越过白黑名单授权边界；不代替用户拍板红线事项',
  '["TABLE_REUSE_FIRST","REDLINE改代码五确认","跑批两次即止"]',
  '["desk_default_workspace/多AI协作指挥台-方案.md","desk_default_workspace/多AI组织体系-方案.md"]',
  '{"背景":"智枢记忆+协作指挥台已上线；术语:交底包=任务自带的背景/约束/验收;红线:删/重启共享系统须名单放行"}',
  'decision(带anchor) + 方案文档 + collab_task[](含brief)', 'active'),
 ('post-reviewer','owner','reviewer','复盘员',
  '对照 brief 验收每个任务，未完成要查因、给补救与改派建议，出复盘报告',
  '逐项核对 acceptance；写 postmortem/growth；给「怎么救这个 AI」的具体动作',
  '不改动业务代码；不替执行 AI 收尾；不复盘已达标任务',
  '["REDLINE踩坑必沉淀","汇报表述铁律"]', '[]',
  '{"飞轮":"失败→postmortem→rule/growth→下次任务 brief 引用"}',
  '复盘报告 + 补救动作 + 是否重派结论', 'active')
ON CONFLICT (user_id, post_key) DO NOTHING;

INSERT INTO mem.org_post_holder (user_id, post_id, roster_id, provider_desc, switch_reason)
VALUES ('owner','post-president','opencode','Strata :18500 + opencode-cli','初始配置：用户拍板「本地 Strata api + OpenCode」先当总监')
ON CONFLICT DO NOTHING;
INSERT INTO mem.org_post_holder (user_id, post_id, roster_id, provider_desc, switch_reason)
VALUES ('owner','post-reviewer','catpaw','妙手 CatPaw + Strata 本地','初始配置：复盘验收')
ON CONFLICT DO NOTHING;

-- ── migrations/2026-12-01-skill.sql ──
-- 2026-12-01 用户定：AI 时代 skill 是很核心的东西，值得单独建表管理。
-- 目标：skill 从「本地文件目录」升级为「数据库真源 + 元数据 + 审计 + 命中记录 + 按需加载」。
--
-- 设计：沿用库内既有双表套路（preset_registry 注册表 + mem.doc 正文）。
--   mem.skill   —— 注册表/元数据（列表筛选、命中统计、gate 注入优先级）
--   mem.doc     —— 正文（kind='skill'，复用版本历史 + 全文搜索）
--   mem.skill_hit —— 每次被 gate/MCP 加载的命中记录，供复盘（哪些常命中、哪些从没命中）
--
-- 幂等：全部 if not exists / add column if not exists。执行需用户批红。

create table if not exists mem.skill (
    id            text primary key,              -- 业务主键，如 mcode/agent-brief
    title         text not null,                 -- 展示标题
    description   text not null default '',      -- 一句话：它是干什么的（召回用）
    when_to_use   text not null default '',      -- 适合场景
    when_not      text not null default '',      -- 不适合场景（边界，防误用）
    category      text not null default '',      -- 分类：审查类/上下文类/会话类/需求类/工程类/工具类
    tags          jsonb not null default '[]'::jsonb,  -- 标签：["证据阶梯","两次法则"]
    source        text not null default '',      -- 来源：mcode-stack / local / manual
    ref           text not null default '',      -- 指向 mem.doc.path（正文真源）
    priority      int  not null default 50,      -- 0-100，越大越靠前；skill 默认 50
    pinned        boolean not null default false,-- 无条件置顶（慎用，默认 false）
    enabled       boolean not null default true, -- 停用即不再被检索/注入
    version       int  not null default 1,       -- 内容版本（正文改一次 +1）
    hit_count     bigint not null default 0,     -- 累计命中次数（冗余计数，复盘用）
    last_hit_at   timestamptz,
    note          text not null default '',
    created_at    timestamptz not null default now(),
    updated_at    timestamptz not null default now()
);

-- user_id 放最后单独 add column，兼容「先建表后加列」的幂等套路（同 apikey-plain.sql）。
alter table mem.skill add column if not exists user_id text not null default 'owner';

create index if not exists idx_skill_user_enabled on mem.skill (user_id, enabled);
create index if not exists idx_skill_category     on mem.skill (category);
create index if not exists idx_skill_tags_gin     on mem.skill using gin (tags);

-- 命中审计：skill 被「检索命中但没展开」与「真正加载（gate/MCP skill_get）」都记，action 区分。
create table if not exists mem.skill_hit (
    id            bigint generated by default as identity primary key,
    skill_id      text not null,                 -- mem.skill.id
    action        text not null,                 -- recall=检索命中 / load=真正加载 / gate=gate注入
    query         text not null default '',       -- 触发召回的 query（复盘：什么场景在找它）
    query_hash    text not null default '',
    source        text not null default '',       -- mcp / panel / gate / import
    conversation_id text not null default '',
    project       text not null default '',
    ok            boolean not null default true,  -- 是否被采纳（展开/采用）
    created_at    timestamptz not null default now()
);

create index if not exists idx_skill_hit_skill on mem.skill_hit (skill_id, created_at desc);
create index if not exists idx_skill_hit_created on mem.skill_hit (created_at desc);

-- mem.doc 正文复用：skill 正文存 path=skills/<id>.md，kind='skill'。
-- doc 表本身无 category/tags/priority，全部落在 mem.skill 注册表里，两者用 ref 关联。
-- 为支持「正文改动自动升 version」，这里只登记 kind 是既有值，无需改 doc 表结构。;

-- ── migrations/2026-12-02-conv-message-archive.sql ──
-- 智枢记忆：聊天原文冷热分层（热表 mem.conv_message 只留约 14 天，超期原文原子搬到 back.conv_message）
--
-- 背景：聊天原文全量热留 mem.conv_message（实测 232,877 行 / 626MB，近 30 天增 165,418 行），
--       整库 894MB，无归档、无生命周期。本迁移只建结构；数据搬迁由
--       tools/archive_conv_message.py 分批原子执行（WITH moved AS (DELETE ... RETURNING *)
--       INSERT INTO back...），不在 DDL 里搬数据。
--
-- 幂等：全部 if not exists / or replace，可重复执行。
-- 库：仅本地 docker（zhishu-mem-pg / db=mem）；执行时 --dsn 显式指向本地。

create schema if not exists back;

-- 冷表：列与默认值与热表逐列一致（LIKE INCLUDING DEFAULTS）；
-- 不抄热表的 pkey / conv_idx / created_idx（冷数据只用于按会话回查原文，
-- 另建一个小索引 (conversation_id, seq) 足够）。
create table if not exists back.conv_message (like mem.conv_message including defaults);

create index if not exists back_conv_message_conv_seq_idx
  on back.conv_message (conversation_id, seq);

-- 读取视图：回查原文（conv_get / conv_search / 审计 / 面板）统一走它；
-- 写入路径（ingest / sync / import_*）仍只写热表；同步游标保持热表语义。
create or replace view mem.conv_message_all as
select * from mem.conv_message
union all
select * from back.conv_message;

-- ── migrations/2026-12-02-flow-model.sql ──
-- 2026-12-02 flow model: mem.flow_process/flow_node/flow_edge (t-20261202-808f66)
-- Nodes carry source (origin doc/decision); first instance = multi-ai-nightly (migrated node-by-node).

create table if not exists mem.flow_process (
    id          text primary key,
    user_id     text not null default 'owner',
    title       text not null,
    description text not null default '',
    status      text not null default 'active',
    owner_post  text not null default '',
    source_doc  text not null default '',
    updated_at  timestamptz not null default now()
);

create table if not exists mem.flow_node (
    id         bigserial primary key,
    flow_id    text not null references mem.flow_process(id),
    seq        integer not null,
    title      text not null,
    executor   text not null default '',
    gate       text not null default '',
    artifact   text not null default '',
    status     text not null default 'pending',
    source     text not null default '',
    updated_at timestamptz not null default now(),
    unique (flow_id, seq)
);

create table if not exists mem.flow_edge (
    id         bigserial primary key,
    flow_id    text not null references mem.flow_process(id),
    from_seq   integer not null,
    to_seq     integer not null,
    relation   text not null default 'flow_next',
    note       text not null default '',
    updated_at timestamptz not null default now()
);

alter table mem.flow_process add constraint flow_process_status_ck
  check (status in ('active','paused','archived'));
alter table mem.flow_edge add constraint flow_edge_rel_ck
  check (relation in ('flow_next','flow_branch','flow_loop'));

create index if not exists idx_flow_node_flow on mem.flow_node (flow_id, seq);
create index if not exists idx_flow_edge_flow on mem.flow_edge (flow_id);

-- first instance: multi-ai-nightly (逐节点录入，来源 flows/multi-ai-nightly.md / docs/ops/ai-session-orchestration-20261130.md §5)
insert into mem.flow_process (id, title, description, status, owner_post, source_doc)
values ('flow:multi-ai-nightly', '多 AI 夜间协同流转', '夜间无人值守：思路拆卡→派工→本地单槽执行→看门狗→独立验收→日报交接',
        'active', 'arbiter', 'flows/multi-ai-nightly.md')
on conflict (id) do nothing;

insert into mem.flow_node (flow_id, seq, title, executor, gate, artifact, status, source) values
('flow:multi-ai-nightly', 1, '人写思路与验收', '人', '无（人主动）', 'task_board 思路卡', 'done', 'docs/ops/ai-session-orchestration-20261130.md §5'),
('flow:multi-ai-nightly', 2, 'AI 自动拆分方案/任务/请示', '远端 WorkBuddy+混元', 'decide 夜间跳过', 'task_board 子卡 + split 留痕', 'active', 'docs/ops/ai-session-orchestration-20261130.md §5'),
('flow:multi-ai-nightly', 3, '派工：方案/看门狗给远端，批处理给本地', '调度器', '本地单槽排队', 'running 卡 + owner/watcher', 'active', 'docs/ops/ai-session-orchestration-20261130.md §5'),
('flow:multi-ai-nightly', 4, '本地单槽顺序执行', '本地 Paseo+Pi+Strata', '空闲才发(/metrics)', '产物路径 + 锁', 'active', 'docs/ops/ai-session-orchestration-20261130.md §5'),
('flow:multi-ai-nightly', 5, '看门狗巡检心跳/产物/卡状态', '远端 WorkBuddy+混元', '只写事故不重启', '事故卡 / 心跳', 'active', 'docs/ops/ai-session-orchestration-20261130.md §5'),
('flow:multi-ai-nightly', 6, '独立验收，结论写回', 'watcher 会话', 'accept', 'accept_result 写回', 'active', 'docs/ops/ai-session-orchestration-20261130.md §5'),
('flow:multi-ai-nightly', 7, '日报 + 下一条动作 + 交接', '远端 WorkBuddy+混元', '无 next_action 不归档', 'daily md + next_action', 'active', 'docs/ops/ai-session-orchestration-20261130.md §5')
on conflict (flow_id, seq) do nothing;

insert into mem.flow_edge (flow_id, from_seq, to_seq, relation, note) values
('flow:multi-ai-nightly', 1, 2, 'flow_next', ''),
('flow:multi-ai-nightly', 2, 3, 'flow_next', ''),
('flow:multi-ai-nightly', 3, 4, 'flow_next', ''),
('flow:multi-ai-nightly', 4, 5, 'flow_next', ''),
('flow:multi-ai-nightly', 5, 6, 'flow_next', ''),
('flow:multi-ai-nightly', 6, 7, 'flow_next', ''),
('flow:multi-ai-nightly', 5, 4, 'flow_branch', '故障回路：看门狗发现问题回到本地执行')
on conflict do nothing;

-- bind arbiter default flow
alter table mem.ai_roster add column if not exists default_flow_id text not null default '';
update mem.ai_roster set default_flow_id='flow:multi-ai-nightly', updated_at=now() where id='catpaw';


select id, title, status, owner_post from mem.flow_process;

-- ── migrations/2026-12-02-post-model.sql ──
-- 2026-12-02 post model: ai_roster post fields + one-post-one-owner exclusivity (t-20261202-3905a3)
--
-- New columns (all with defaults; existing 5 identity rows stay compatible):
--   post_title / duties / rules_refs(jsonb) / context_pack_path / handover_doc_path / exclusive
--
-- Exclusivity: partial unique index - at most one enabled+exclusive row per (user_id, role).
-- Backfill included: catpaw = current arbiter (role=arbiter, exclusive=true).
-- Idempotent: safe to re-run.

alter table mem.ai_roster add column if not exists post_title text not null default '';
alter table mem.ai_roster add column if not exists duties text not null default '';
alter table mem.ai_roster add column if not exists rules_refs jsonb not null default '[]'::jsonb;
alter table mem.ai_roster add column if not exists context_pack_path text not null default '';
alter table mem.ai_roster add column if not exists handover_doc_path text not null default '';
alter table mem.ai_roster add column if not exists exclusive boolean not null default false;

update mem.ai_roster
   set role = 'arbiter', exclusive = true, updated_at = now()
 where id = 'catpaw';

create unique index if not exists uq_ai_roster_exclusive_role
  on mem.ai_roster (user_id, role)
  where exclusive and enabled;


select id, role, exclusive, enabled from mem.ai_roster order by id;

-- ── migrations/2026-12-02-roi-model.sql ──
-- 2026-12-02 ROI/four-quadrant model (t-20261202-a23843)
-- Formula: roi_score = round(importance*2 + urgency*1.5, 1)
-- quadrant: Q1 imp>=4&urg>=4; Q2 imp>=4&urg<4; Q3 imp<4&urg>=4; Q4 else
-- Spec doc: cloud/owner/roi-model-20261202.md (mem.doc kind=spec)

alter table mem.collab_task add column if not exists importance smallint not null default 3;
alter table mem.collab_task add column if not exists urgency smallint not null default 3;
alter table mem.collab_task add column if not exists roi_score numeric(4,1) not null default 9.0;
alter table mem.collab_task add column if not exists quadrant text not null default 'Q4';

alter table mem.task_board add column if not exists importance smallint not null default 3;
alter table mem.task_board add column if not exists urgency smallint not null default 3;
alter table mem.task_board add column if not exists roi_score numeric(4,1) not null default 9.0;
alter table mem.task_board add column if not exists quadrant text not null default 'Q4';

alter table mem.collab_task add constraint collab_task_quadrant_ck
  check (quadrant in ('Q1','Q2','Q3','Q4'));
alter table mem.task_board add constraint task_board_quadrant_ck
  check (quadrant in ('Q1','Q2','Q3','Q4'));
alter table mem.collab_task add constraint collab_task_imp_ck
  check (importance between 1 and 5);
alter table mem.collab_task add constraint collab_task_urg_ck
  check (urgency between 1 and 5);

create index if not exists idx_collab_task_roi
  on mem.collab_task (user_id, roi_score desc);
create index if not exists idx_task_board_roi
  on mem.task_board (user_id, roi_score desc);

-- ── migrations/2026-12-02-task-run-log.sql ──
-- 2026-12-02 任务执行日志真源：mem.task_run_log + 状态机原子防重（t-20261202-6a183f）。
--
-- 目标：任何任务任意时刻可从日志回答「哪个模型/哪个AI/什么时间/执行方式/
-- 完成了哪些/未完成哪些/验收结果」。claim/finish/heartbeat/handoff/timeout_sweep
-- 全部联动写日志；claim 用条件 update + rowcount 判定做数据库层原子防重。
--
-- 执行前需用户批红；回滚见 2026-12-02-task-run-log-rollback.sql。
-- 幂等：全部 if not exists，可重复执行。

create table if not exists mem.task_run_log (
    id               bigserial primary key,
    user_id          text        not null default 'owner',
    task_id          text        not null,
    run_id           text        not null default '',
    seq              integer     not null default 0,
    ai_id            text        not null default '',
    model            text        not null default '',
    vendor           text        not null default '',
    tool             text        not null default '',
    via              text        not null default '',
    event            text        not null default '',
    state_before     text        not null default '',
    state_after      text        not null default '',
    done_items       jsonb       not null default '[]'::jsonb,
    undone_items     jsonb       not null default '[]'::jsonb,
    acceptance_result jsonb      not null default '{}'::jsonb,
    anchor           text        not null default '',
    note             text        not null default '',
    started_at       timestamptz not null default now(),
    ended_at         timestamptz
);

alter table mem.task_run_log drop constraint if exists task_run_log_event_ck;
alter table mem.task_run_log add constraint task_run_log_event_ck
    check (event in ('claim','heartbeat','progress','finish','fail','timeout','handoff',
                     'reassign','escalate','import',
                     'blocked','claim_forced','dispatch_forced','timeout_skip',
                     'audit_pass','audit_conditional_pass','audit_reject','review_missing',
                     'task_update','dispatch'));

create index if not exists idx_task_run_log_task on mem.task_run_log (user_id, task_id, id);
create index if not exists idx_task_run_log_ai on mem.task_run_log (user_id, ai_id, started_at desc);

comment on table mem.task_run_log is
'2026-12-02 任务执行日志：谁/哪个模型/什么时间/执行方式/完成项/未完成项/验收结果';


select 'task_run_log' as t, count(*) from information_schema.tables
 where table_schema='mem' and table_name='task_run_log';

-- ── migrations/forgot-password-ddl.sql ──
-- 「忘记密码」建表 DDL（待用户批红，**未执行**）
--
-- 为什么要这张表（三行）：
-- 1) 改密要能落一个「智枢侧的新密码」，而老库 mz_user 是明文且属于「不写老站任何表」的红线；
-- 2) 新建 public.web_credential 存 bcrypt 哈希，登录时先查它、命中就不再走老库密码；
-- 3) 删行即回滚到老密码，不动老站一行、不影响老站登录，可逆。
--
-- 同样待批的还有：x_observe_email_code 加 purpose 列（login|reset 分开）。
-- 若用户不批新增列，可退化为「email 前缀 reset:<email>」实现，不碰结构但语义变脏。

create table if not exists public.web_credential (
  user_ref      text primary key,
  email         text not null,
  password_hash text not null,
  updated_at    timestamptz not null default now()
);

create index if not exists web_credential_email_idx on public.web_credential (lower(email));

alter table if exists x_observe_email_code
  add column if not exists purpose text not null default 'login';

do $$
begin
  if not exists (
    select 1 from pg_constraint where conname = 'x_observe_email_code_purpose_chk'
  ) then
    alter table x_observe_email_code
      add constraint x_observe_email_code_purpose_chk check (purpose in ('login', 'reset'));
  end if;
end $$;

-- 回滚（整份 DDL 的反向操作）
-- drop table if exists public.web_credential;
-- alter table x_observe_email_code drop constraint if exists x_observe_email_code_purpose_chk;
-- alter table x_observe_email_code drop column if exists purpose;

-- ⚠ 列说明（给后来人）：若采用「零 DDL」方案，x_observe_email_code.email 这一列**不纯**——
--   登录码存 `<email>`，改密码存 `reset:<email>`。任何读这张表的地方都必须走
--   api/internal/httpapi/web_reset.go 的 splitAddr()/joinAddr() 这一对入口，
--   不许自己 strings.HasPrefix(..., "reset:")；「最近给谁发过码」这类列表查询要
--   显式 `WHERE email NOT LIKE 'reset:%'` 才能只列登录码。;

-- ── 预设种子（公开层，build_init_sql.py 从库里导出）────────────────────
delete from mem.preset_registry where kind = 'doc';
delete from mem.doc where path like 'presets/%';
insert into mem.doc (path, kind, title, body, hash, updated_at, visibility) values ('presets/flow/docs/evolution.md', 'preset', '进化协议 · 评估 → 改进 → 测试 → 保留或回滚', '# 进化协议 · 评估 → 改进 → 测试 → 保留或回滚

> 一个只能向前转的棘轮：**只保留有改进的改动，退步一律干净回滚。**
> 思路来自 [darwin-skill](https://github.com/alchaincyf/darwin-skill)（MIT，受 Karpathy autoresearch 启发）
> 与微软研究院 SkillLens / SkillOpt 的 validation-gated 框架。

这个项目有两个资产，各有一套评测：

| 资产 | 评什么 | 手段 |
|---|---|---|
| 内核（本仓库） | 方法写得清不清楚、能不能跑、有没有护栏 | `node scripts/score.mjs`（九维结构分，0–100） |
| 语料（你的私有仓库） | 数据干不干净、引用有没有断、索引新不新 | 下面「语料体检」清单 |

**结构分不等于效果分。** `score.mjs` 只做静态检查；方法好不好用，只能在 `examples/` 上真跑一遍看输出。

## 九维结构分

| 维度 | 权重 | 查什么 |
|---|---|---|
| 可执行具体性 | 15 | 模糊措辞（建议 / 可以考虑 / 视情况而定 / 尽量）越少越高 |
| 结构完整性 | 15 | SKILL 头部、四条内核规则、八个模板是否齐 |
| 失败模式编码 | 12 | `kernel/principles.md` 里失效条件与反例的密度 |
| 高风险黑名单 | 10 | 破坏性操作是否明文列禁（`reset --hard`、`--force`、推公开库、写密码） |
| 可验证性 | 12 | `init/capture/search/q/recall/check/lint-packs/score.mjs` 与 `examples/` 在不在（9 项） |
| 模板与契约一致 | 10 | 每个模板都有 `type:`，与 `record-types.md` 对得上 |
| 隐私护栏 | 10 | 三级隐私定义 + 独立的 `PRIVACY.md` |
| 无个人数据 | 8 | 扫描邮箱、内网 IP、本机路径、连接串、令牌（代码块内的示例不算） |
| 文档可达 | 8 | README 讲清安装与许可证，站内链接不悬空 |

权重是调过的，不是神圣比例；改权重必须同时改这一页和 `score.mjs`，否则下一轮评分不可比。

## 五个阶段

**Phase 1 · 基线**
跑 `node scripts/score.mjs`，记下总分和每一维。找**加权缺口最大**的那一维：
`加权缺口 = 权重 × (满分 − 当前) / 满分`。不要挑权重最低的那项来刷分。

**Phase 2 · 单维改进**
一轮**只改一个维度**。改完 `git commit` 一个独立提交，能单独回滚。

**Phase 3 · 测试**
```bash
node scripts/score.mjs                     # 结构分
node scripts/init.mjs /tmp/demo --no-git   # 冒烟：脚手架还能生成干净仓库
node scripts/lint-packs.mjs <你的语料仓库>        # 包契约（示例包故意不过，看它报哪几项）
```
三项有一项挂，本轮作废。

**Phase 4 · 独立评分**
评分不能自己改自己评。换一个 agent / 换一个模型，只给它「改动前后两份文件 + 评分标准」，
让它独立打分。同一轮里改的人和评分的人不许是同一个会话。

**Phase 5 · 保留或回滚**
- 新分 > 旧分 → 保留，基线前进
- 新分 ≤ 旧分 → `git revert <commit>`（**不许** `git reset --hard`）
- 单轮涨幅 < 1 分 → 停手。继续磨只是为了凑分，是在堆冗余

改完给人看 diff 与分数变化，再决定要不要进下一轮。

## 反例黑名单

1. 同一个会话又改又评（LLM 自评准确率约一半，等于没评）
2. 用 `git reset --hard` 当回滚手段
3. 为凑分堆冗余段落
4. 一轮内改多个维度（改动不可归因）
5. 跳过 `examples/` 实测直接宣布改进
6. 把权重改高来提分
7. 静默跳过失败项
8. 把真实个人数据写进 `examples/` 换测试覆盖

## 语料体检（私有仓库那侧）

每次大改后跑一遍，四项全过才算干净：

```bash
node <内核>/scripts/check.mjs --selftest    # 体检脚本自己先过阳性对照
node <内核>/scripts/check.mjs               # FAIL 阻断，WARN 只提示节律/派生层
node <内核>/scripts/search.mjs "随便一个词" --limit 3   # 检索还能命中
git status --porcelain                      # 没有意外改动
```

另外人工核对三件（脚本不判断）：

- 新写的记录有没有 front matter，字段是否按 `record-types.md`
- `refs` 指向的块是否真实存在（断链比没写更糟）
- `priv: secret` 的内容有没有误进可提交目录

## 当前基线

| 日期 | 结构分 | 改了什么 |
|---|---|---|
| 2026-11-08 | 67.5 | 首次评分：SKILL 头部读取失败（BOM）、缺禁止清单、README 缺许可证 |
| 2026-11-08 | 95.0 | 修 BOM 解析、补禁止清单、删四处模糊措辞、重写 README（含许可证与站内链接） |
| 2026-11-10 | 100.0 | 补写入层（capture/search/q/recall/check + lib）、修 adapters 判据、统一 inbox 分片、清掉 4 处模糊措辞 |

下一次改动请在这里追加一行，写明分差与原因。分差为负的改动不该留在主线上。
', '3e6c514c2ef9176a', now(), 'public');
insert into mem.preset_registry (key, kind, ref, group_name, note, updated_at) values ('preset:presets/flow/docs/evolution.md', 'doc', 'presets/flow/docs/evolution.md', 'flow', 'seed', now());
insert into mem.doc (path, kind, title, body, hash, updated_at, visibility) values ('presets/flow/docs/flywheel.md', 'preset', '数据飞轮：每天自检，持续打通', '# 数据飞轮：每天自检，持续打通

> 2026-11-13 · 内核方法文档
> 目标：打开任何 AI 工具，只装 `ai-native-self-kernel`，就能自动用上帖子、会话、摘要、记忆、本地 md、结构化库；以后再加向量和图谱。

## 1. 边界

| 仓库 | 角色 | 放什么 | 不放什么 |
|---|---|---|---|
| `omnihist`（公开） | 子技能 / 采集器 | 16 类工具的适配器、同步方法、MCP | 任何个人内容 |
| `ai-native-self-kernel`（公开） | 唯一入口 | 协议、检索脚本、setup、飞轮自检 | 个人语料、账号、路径数据 |
| `ai-native-self`（私有） | 数据 | 决策、事件、实体、复盘、摘要、同步脚本 | 公开方法 |

`omnihist` 以 npm 依赖 + 文档引用的方式接进内核，不把它的代码复制进公开内核，也不把个人数据放进公开仓库。

## 2. 飞轮的四条链路

```
① 采集            ② 归一            ③ 索引              ④ 使用
omnihist ───────▶ SQLite 会话库 ───▶ PG mem.conv ───▶ recall / history
vault md ───────▶ Markdown 真相 ───▶ PG mem.doc  ───▶ search / q
zhishu 业务 ────▶ PG zhishu/coord ─▶ search_docs ───▶ zhishu.mjs
                                                         │
                                          ⑤ 写回 capture.mjs / decisions
                                                         │
                                                      回到 ①
```

## 3. 主动推送 + 定时增量

两条路互补：

| 方式 | 触发 | 延迟 | 用途 |
|---|---|---|---|
| 主动推送 `push.mjs` | 刚定完结论/方案 | 秒级 | 让下一个工具立刻看到 |
| 定时增量 `sync-all.ps1` | 每小时 | ≤1 小时 | 兜底、补漏 |

主动推送做三件事：写语料库（Markdown 真相）→ 刷 PG `mem.doc` → 打印刚写入的那条。
配套查询 `feed.py` 只列最近 72 小时的文档和会话，别的工具问“我最近定了什么/最先做什么”时先跑它。

```bash
node scripts/push.mjs "决定：智枢用 buildd 推送，但先不执行" --tool mausbot --type decision --topic zhishu,buildd
python scripts/feed.py --limit 10
```

## 4. 当前状态（2026-11-13）

| 数据 | 采集 | 索引 | 查询 | 状态 |
|---|---|---|---|---|
| 会话 | omnihist sync（16 类工具） | SQLite + `mem.conv` 元数据 | `history.mjs` | ✅ |
| 记忆/决策 | vault Markdown | `mem.doc` + 全文索引 | `search.mjs` / `recall.mjs` | ✅ |
| 帖子/内容 | 智枢 PG | `cms.search_docs` 117,454 条 | `zhishu.mjs` | ✅ |
| 结构化业务 | zhishu / coord PG | 直查 | SQL | ✅ |
| 定时任务定义 | WorkBuddy / OpenMausBot / Windows | `mem.task` + `state/tasks` | `tasks.py list` | ✅ |
| 向量 | — | 计划 pgvector + BGE-M3 | — | ⏳ |
| 图谱 | — | 计划 `mem.entity` / `mem.edge` | — | ⏳ |

规模参考：会话 2,586 个 / 75,310 条消息；文档 109 条；检索文档 117,454 条。

## 4. 每天的自检

`scripts/flywheel.py` 每天 07:30 跑四项：

1. omnihist 最新会话时间（>26h WARN，>72h FAIL）。
2. 用已知事实 `pdb-pg` 做 `history.mjs` 冒烟，0 命中即 FAIL。
3. 语料体检（`check.mjs`）：FAIL 数只记 WARN，因为历史语料有存量债务。
4. PG `mem` 可达、文档/会话数正常（>72h 滞后 WARN）。

输出：`state/flywheel/YYYY-MM-DD.md`，一行结论 PASS/FAIL + 每项证据。
FAIL 退出码 1，方便以后挂到别的调度器。

## 5. 一条命令装好

```bash
node scripts/setup.mjs --vault "<?????>" --install-deps --tasks
```

它做五件事（幂等）：

1. 检查 Node ≥22 与语料库目录。
2. 检查/安装 `omnihist`。
3. 把技能装进 Claude Code、WorkBuddy、Cursor、Codex、Trae。
4. 首次 `omnihist sync` + 同步到 PG `mem`。
5. Windows 下注册三个计划任务：每小时同步、每天 07:00 摘要、每天 07:30 飞轮自检。

## 6. 每次任务结束的写回

出现下面任一情况，结束前必须 `capture.mjs`：

- 定了方案、取舍、边界 → `decision`
- 跑通可复用流程 → `artifact`
- 发现用户偏好/纠正 → `event`
- 产出文件 → `artifact`（写绝对路径）

不写回，飞轮就只进不出，下一次还要重新问。

## 7. 失败处理顺序

1. `omnihist sync` 是否成功、`omnihist stats` 的 last 是否当天。
2. `sync-mem-pg.py` 是否连上 PG；`mem.doc` / `mem.conv` 是否增长。
3. `history.mjs "pdb-pg"` 是否有命中。
4. `check.mjs` 的 FAIL 是否新增（存量 55 项属于语料债务，单独清理）。
5. 三个计划任务是否 Ready、上次结果是否 0。

## 8. 后续阶段

- P3：`MEM_PG_DSN` 指向 `pdb-pg` 的 `mem` 库，跨机共享。
- P4：向量检索（BGE-M3 + pgvector，先文档后会话）。
- P5：图谱（实体/关系抽取，`mem.entity` / `mem.edge`）。
- P6：反馈闭环（命中/未命中写回，自动补摘要）。
', 'fc419e8a71407d9d', now(), 'public');
insert into mem.preset_registry (key, kind, ref, group_name, note, updated_at) values ('preset:presets/flow/docs/flywheel.md', 'doc', 'presets/flow/docs/flywheel.md', 'flow', 'seed', now());
insert into mem.doc (path, kind, title, body, hash, updated_at, visibility) values ('presets/flow/docs/getting-started.md', 'preset', '从零开始：建自己的私有库，并让任何 AI 用上', E'# 从零开始：建自己的私有库，并让任何 AI 用上

> 目标：10 分钟内拥有一个只属于你的 Markdown 语料库，任何 AI 工具装上技能后都能读写它。

## 0. 两个仓库，别搞混

| 仓库 | 公开？ | 放什么 |
|---|---|---|
| `ysyluminous/ai-native-self`（本仓库） | 公开 | 方法、协议、脚本、模板 |
| 你自己的私有仓库（本页第 2 步生成） | **私有** | 你的决策、事件、实体、复盘、原文 |

公开仓库里没有任何个人数据；私有库永远不要公开。

## 1. 装内核

需要 Node 22+ 和 git。

```bash
git clone https://github.com/ysyluminous/ai-native-self.git ai-native-self-kernel
cd ai-native-self-kernel
```

国内网络直连 GitHub 不通时，给 git 配代理，例如
`git config --global http.proxy http://127.0.0.1:7897`。

## 2. 生成你的私有语料库

```bash
node scripts/init.mjs C:\\work\\my-life --priv private
```

- 会建 `inbox/ decisions/ entities/ reviews/ artifacts/ packs/ secret/ index/` 等目录
- 写好 `AGENTS.md` 和第一份月度倾倒文件
- 默认 `git init`，不会推任何远端
- macOS / Linux 把路径换成 `~/my-life`

## 3. 把技能装进你的 AI 工具

```bash
node adapters/install.mjs --vault C:\\work\\my-life --force
```

会自动装进：Claude Code、Trae、Trae CN、WorkBuddy、Cursor、Codex、OpenCode。
其他工具：把 `adapters/SKILL.md.tmpl` 渲染后的内容放进它的 skills 目录，或把安装脚本最后打印的常驻规则贴进设置。

## 4. 验证

1. 在任意已装技能的工具里开新会话，说：
   「记一下：我今天决定先用 Markdown 做唯一真相，不建数据库。」
2. 再问：「我之前定过什么？」
3. 它应该能引用刚写的那条，并给出 `inbox/YYYY-MM.<tool>.md` 的路径。

失败时按顺序查：

```bash
node scripts/check.mjs C:\\work\\my-life     # 结构体检
node scripts/search.mjs "Markdown" --vault C:\\work\\my-life   # 看索引是否活着
```

（`search.mjs` 等脚本默认读当前目录；在语料库里执行时不需要 `--vault`。）

## 5. 日常怎么用

| 场景 | 说法 | 背后 |
|---|---|---|
| 记一件事 | 「记一下：……」 | `capture.mjs` 追加到 `inbox/` |
| 查以前怎么想 | 「我以前怎么定的？」 | `recall.mjs` / `search.mjs` |
| 定完立刻共享 | 「归档这条决定」 | `push.mjs`（语料库脚本） |
| 看最近定了什么 | 「我最近定了什么？」 | `feed.py`（语料库脚本） |

写只走一个入口，别手改历史块；只追加，不改旧记录。

## 6. 可选：跨工具的完整历史

技能只让你读写语料库。要查「我在别的 AI 里说过什么」，再装对话采集器：

```bash
npm i -g github:ysyluminous/omnihist
omnihist sync
```

之后 `scripts/history.mjs "关键词"` 能查到 16 类工具的会话；`recall.mjs --history` 会把语料结论和对话原文一起给出。

## 7. 可选：PG16 共享层与每日飞轮

`docs/shared-memory.md` 和 `docs/flywheel.md` 写了参考实现：PG `mem` 文档/会话索引、每小时同步、每日摘要与自检。这部分需要 Python + psycopg；只为多机共享和自动化准备，最小用法不需要它。

## 8. 换机器

只 clone 私有库，再跑它自己的 `scripts/bootstrap.mjs`：

```bash
git clone --filter=blob:none --sparse https://github.com/<你的账号>/<私有库>.git C:\\work\\my-life
cd C:\\work\\my-life
git sparse-checkout set scripts decisions entities packs data artifacts inbox state
node scripts/bootstrap.mjs
```

它会自动拉公开内核、补目录链接、建索引、装技能、跑自检。

## 9. 三条硬规则

1. 私有库永远不公开；公开仓库里只放方法。
2. 不把令牌、密码、连接串写进任何 md。
3. 只追加，不改历史；要更正就写新记录并标注 `supersede:`。
', 'bad5af5ed827de12', now(), 'public');
insert into mem.preset_registry (key, kind, ref, group_name, note, updated_at) values ('preset:presets/flow/docs/getting-started.md', 'doc', 'presets/flow/docs/getting-started.md', 'flow', 'seed', now());
insert into mem.doc (path, kind, title, body, hash, updated_at, visibility) values ('presets/flow/docs/history.md', 'preset', '对话召回：把 16 类 AI 工具的历史接进 kernel', E'# 对话召回：把 16 类 AI 工具的历史接进 kernel

kernel 原本只查语料库（Markdown 里的决策、信念、事件）。加上 `scripts/history.mjs` 后，
它还能查你和各个 AI 工具的真实对话。

## 三层分工

| 层 | 仓库 | 放什么 | 谁写 |
|---|---|---|---|
| 对话原文 | `omnihist`（`ysyluminous/omnihist`） | Claude Code、Codex、opencode、WorkBuddy、Qoder、OpenMausBot、DSH、Grok Bot、TRAE 等 16 类工具的会话 | 只读采集 |
| 个人语料 | `ai-native-self`（私有 vault） | 决策、信念、事件、实体、复盘 | 你 + AI 归档 |
| 方法 / 接口 | `ai-native-self-kernel`（本仓库） | 协议、模板、`search.mjs` / `recall.mjs` / `history.mjs` | 维护者 |

`ai-native-self` 通过 `vendor/omnihist` 子模块跟踪上游；升级用
`git submodule update --remote vendor/omnihist`。

## 安装

```bash
npm install -g github:ysyluminous/omnihist
omnihist scan
omnihist sync
```

`omnihist` 会把会话写进 `~/.omnihist/omnihist.db`（SQLite + FTS5，单文件）。

## 定时同步

会话不会自己进库。本机已建两个计划任务：

| 任务 | 频率 | 作用 |
|---|---|---|
| `ai-native-mem-sync` | 每小时 | `omnihist sync` + 同步到 PG `mem`（文档索引、会话元数据） |
| `ai-native-daily-digest` | 每天 07:00 | 写 `state/digests/YYYY-MM-DD.md` 摘要 |
| `ai-native-daily-flywheel` | 每天 07:30 | 四项链路自检，写 `state/flywheel/YYYY-MM-DD.md` |

同步断了的最明显症状：`omnihist stats` 的 `last` 停在几天前，`history.mjs` 查不到最近的对话。
先手动跑一次 `scripts\\sync-all.ps1`，再看任务是否被禁用。

跨工具共享的完整方案（PG16 `mem` schema、上下文预算、工具合规契约）见
[`shared-memory.md`](shared-memory.md)。

## 使用

```bash
# 只查对话
node scripts/history.mjs "协调库为什么改成五段"

# 对话 + 语料一起查
node scripts/recall.mjs "协调库" --history

# 指定来源 / 条数
node scripts/history.mjs "缓存键" --source codex --limit 5
```

返回 `source`、时间、标题、命中片段和 `conversation id`；看全文：

```bash
omnihist show <conversation-id>
```

## 深度整理（可选）

如果要做跨文档多跳检索和带引用的回答，把对话导出成 Markdown，交给 SAG Wiki：

```bash
omnihist export --all --out ~/omnihist-md
```

在 SAG Wiki 里添加 `~/omnihist-md` 和你的 vault 文件夹。SAG Wiki 用 SAG2
（BM25 + 证据判断），建库不调 LLM、不生成 embedding，结果保留原文位置。
它同时提供 CLI 和 Agent Skill，Claude Code / Codex / OpenCode 都能接。

## 边界

- 对话库只在本机，不上传；默认对常见密钥做脱敏。
- TRAE 的完整聊天库是加密的，只能读它的 session memory。
- 对话是「当时说过什么」，不等于「后来定了什么」；决策仍以 `decisions/` 里的记录为准。
', '520b714c8e4d7308', now(), 'public');
insert into mem.preset_registry (key, kind, ref, group_name, note, updated_at) values ('preset:presets/flow/docs/history.md', 'doc', 'presets/flow/docs/history.md', 'flow', 'seed', now());
insert into mem.doc (path, kind, title, body, hash, updated_at, visibility) values ('presets/flow/docs/pg-native-memory.md', 'preset', 'PG 原生记忆：跨机器不再依赖 git', '# PG 原生记忆：跨机器不再依赖 git

> 2026-11-13 · 内核方法文档
> 结论：跨机器以 PG16 `mem` 为共享层，Markdown 保留为本地日志与导出，不再作为跨机同步的唯一通道。

## 1. 为什么改

git 适合版本化，不适合当跨机实时共享：

- 两台机器要同时写，会冲突、要合并、要处理代理和凭据。
- 公司电脑只能只读切片，写不进去；个人电脑的写入也不会自动出现在公司电脑。
- 手机、临时工具、网页端更难接。

PG 适合当共享层：一处写入，所有机器立刻可查；权限、行级隔离、备份都能做。

## 2. 目标结构

```
写入（任一机器）                   共享层                    读取（任一机器）
push.mjs / MCP remember ──▶ PG16 mem.doc / mem.conv ──▶ zhishu-search MCP / REST
                                  mem.entity / mem.edge          （自动路由）
本地 Markdown（追加日志/导出）──▶ 定期快照（可选）
```

- **PG 是共享真相**：文档块、会话元数据、实体、关系、任务。
- **Markdown 是本地日志与导出**：离线可读、可 git 备份、可迁移；不再要求两台机器同步同一个 git 分支。
- **检索服务只有一处**：智枢 `zhishu-search` 同时查业务数据和个人记忆。

## 3. 表结构

```sql
create schema if not exists mem;

-- 文档/块：整篇 md 或 inbox 里的单个 capture 块
create table mem.doc (
  path text primary key,        -- 文件路径 或 文件#块id
  kind text not null,           -- decision/event/entity/artifact/note/state
  title text not null default '''',
  body text not null default '''',
  hash text not null,
  updated_at timestamptz not null default now()
);

-- 会话元数据（全文仍在 omnihist，不搬 1.5GB）
create table mem.conv (
  id text primary key, source text, external_id text, title text, project text,
  cwd text, model text, created_at timestamptz, updated_at timestamptz,
  message_count integer, snippet text, hash text
);

-- 图谱：实体与边（来自 frontmatter 的 refs / topic）
create table mem.entity (
  id text primary key, kind text, name text, updated_at timestamptz
);
create table mem.edge (
  src text, dst text, relation text, weight integer,
  updated_at timestamptz, primary key (src, dst, relation)
);

-- 定时任务定义
create table mem.task (...);  -- 见 docs/task-registry.md
```

当前规模（2026-11-13）：文档 244、会话 2,595、实体 350、关系 269。

## 4. 写入

- 主动：`push.mjs` 写一条 → 立刻 upsert `mem.doc` → 图谱同步。
- 批量：`sync-mem-pg.py` 扫语料库 → 文档/块、实体、边。
- 会话：`omnihist sync` → `sync-mem-pg.py` 只写元数据。
- 以后加 MCP 工具 `remember`：任何 AI 直接写 PG，不必先落 md。

写入规则：`path` 或 `id` 幂等；`hash` 没变就跳过；只追加新记录，不覆盖历史结论（用 `supersede` 表示更正）。

## 5. 读取与路由

统一入口：`zhishu-search`（REST + MCP，`127.0.0.1:8765`）。

- `source=mem`：个人记忆文档与会话。
- `source=zhishu`：X、CMS、内容库。
- `source=coord`：任务、决策。
- 不传 source：跨源检索，按相关度混合。

MCP 工具已有 `search / get_document / stats / freshness / chat`；个人记忆作为 `mem.doc` / `mem.conv` 两个来源接入。
`zhishu.mjs` 会自动发现服务，失败时尝试拉起 `run.py`。

## 6. 跨机器

1. 共享 PG 建库 `mem`（同一实例，独立库）。
2. 每台机器设置用户级环境变量 `MEM_PG_DSN`（只放环境变量，不写仓库）。
3. 同步脚本与计划任务自动写共享库；不需要 git push。
4. 读端把 `MEM_DSN` 指到同一个库；服务只读。
5. 权限：写账号只授权 `mem` schema；读账号只读；不要把 postgres 超级用户发给每台机器。

## 7. 向量与图谱

- **图谱**：已落 `mem.entity` / `mem.edge`，来自 `refs` 和 `topic`；下一步加 `related(id, depth)` 查询与 MCP 工具。
- **向量**：当前共享 PG 没有 `pgvector`（只有 `pg_trgm`）。两条路：
  1. 在 PG 镜像里安装 `vector` 扩展，加 `mem.doc_embedding`；
  2. 用独立向量服务（BGE-M3）存 embedding，PG 只存引用。
- 没有向量之前，检索用 `pg_trgm` + 标题/正文权重，已能覆盖“我以前定过什么”。

## 8. 边界与取舍

- PG 做主存后，Markdown 仍是可读、可导出的备份；不把 md 删掉，避免被单一数据库锁死。
- 共享库只放结构化内容；会话全文留 omnihist，避免 1.5GB 上传。
- 凭据只存在环境变量；公开仓库里没有任何连接串。
- 多机同时写同一 `path` 时以 `updated_at` 最新为准；冲突用 `supersede` 记录，不静默覆盖历史。

## 9. 落地状态

| 项 | 状态 |
|---|---|
| 远程 `mem` 库 | ✅ 已建（与业务库同实例，独立库） |
| 文档/块同步 | ✅ 244 条 |
| 会话元数据 | ✅ 2,595 条 |
| 实体/关系 | ✅ 350 / 269 |
| 智枢检索接入 `mem` | ✅ `/search?source=mem` 可查 |
| MCP 写入 `remember` | ⏳ 下一步 |
| 向量 | ⏳ 需 pgvector 或独立向量服务 |
| 图谱查询接口 | ⏳ 下一步 |
', '4a0ccac6cf991bb8', now(), 'public');
insert into mem.preset_registry (key, kind, ref, group_name, note, updated_at) values ('preset:presets/flow/docs/pg-native-memory.md', 'doc', 'presets/flow/docs/pg-native-memory.md', 'flow', 'seed', now());
insert into mem.doc (path, kind, title, body, hash, updated_at, visibility) values ('presets/flow/docs/shared-memory.md', 'preset', '多 AI 共享记忆、决策与会话', '# 多 AI 共享记忆、决策与会话

> 2026-11-13 · 内核方法文档
> 适用：WorkBuddy、Claude Code、Codex、opencode、Trae、Cursor、Qoder、OpenMausBot 等
> 一句话：**一个真源、三层检索、定时同步、按需取用**。不把 1.5GB 原文塞进上下文。

## 0. 为什么会出现「同一个问题问两遍」

实例：WorkBuddy 让用户提供 Go 仓库路径和线上 PG 账号，说源码不在本机、出不了索引 SQL。
但这两件事早就定过：仓库路径和线上库地址都在私有语料库里。
用 `history.mjs` 查询对应关键词，能直接命中历史记录。

四个根因：

1. **定时同步停了**：omnihist 最后一次 sync 是 2026-11-11，之后两天的会话没进库。
2. **没有强制先查**：技能写了「先读」，但没写成硬规则，工具一急就直接问人。
3. **数据是分片的**：Markdown 语料、omnihist SQLite、智枢 PG、协调库 PG 各在一处，没有统一入口。
4. **没有上下文预算**：工具要么不查，要么把整段对话塞进上下文，干脆不敢查。

## 1. 真源与派生层

| 层 | 位置 | 放什么 | 谁是真相 |
|---|---|---|---|
| L1 语料 | 私有 vault `ai-native-self`（Markdown） | 决策、事实、事件、实体、复盘 | **是** |
| L2 会话原文 | `~/.omnihist/omnihist.db`（SQLite） | 16 类工具的完整对话 | 原文是，结论不是 |
| L3 业务库 | `zhishu` / `coord` PG | 推文、CMS、任务、协调决策 | 是（业务域内） |
| L4 共享索引 | PG16 `mem` schema | 文档索引、会话元数据、摘要、同步水位 | 派生，可重建 |

规则：

- 决策以 vault 的 `decisions/` 为准；对话只是「当时说过什么」，不能覆盖后来的决策。
- `mem` 是派生层，删了能重建；任何写操作只写 L1/L2/L3，再异步同步到 L4。
- 不把大段原文复制到 L4；L4 只存元数据、摘要和定位符。

## 2. PG16 共享层 `mem`

```sql
create schema if not exists mem;

-- 文档索引：vault 里的 md（决策、事件、实体、复盘）
create table mem.doc (
  path text primary key,          -- 相对 vault 的路径
  kind text not null,             -- decision/event/entity/review/artifact/note
  title text not null default '''',
  body text not null default '''',
  hash text not null,             -- sha256，内容没变就跳过
  updated_at timestamptz not null default now()
);
create index doc_body_trgm on mem.doc using gin (body gin_trgm_ops);
create index doc_title_trgm on mem.doc using gin (title gin_trgm_ops);

-- 会话元数据：不存全文，全文留在 omnihist
create table mem.conv (
  id text primary key,            -- source:external_id
  source text not null,           -- workbuddy/opencode/mausbot/...
  external_id text not null,
  title text not null default '''',
  project text not null default '''',
  cwd text not null default '''',
  model text not null default '''',
  created_at timestamptz,
  updated_at timestamptz,
  message_count integer not null default 0,
  snippet text not null default '''', -- 首条用户消息前 300 字
  hash text not null
);
create index conv_updated_idx on mem.conv (updated_at desc);
create index conv_source_idx on mem.conv (source, updated_at desc);
create index conv_snippet_trgm on mem.conv using gin (snippet gin_trgm_ops);

-- 同步水位
create table mem.sync_state (
  name text primary key,
  cursor text not null default '''',
  updated_at timestamptz not null default now()
);
```

设计取舍：

- **不搬 1.5GB 原文**。会话只存标题、时间、来源、首条摘要；要全文再用 `omnihist show <id>` 到原机取。
- 文档索引只存 md（当前 1.4MB），全量可放 PG，跨机可查。
- 以后要向量再单独加 `mem.doc_embedding` / `mem.conv_embedding`，不阻塞现在。

## 3. 同步管线

```
omnihist sync                 # 16 类工具 → ~/.omnihist/omnihist.db
        │
        ├─ sync-mem-pg.py     # 会话元数据 → mem.conv；vault md → mem.doc
        │
        └─ digest.mjs         # 最近 24h 摘要 → state/digests/YYYY-MM-DD.md
```

- 频率：会话同步每小时；摘要在每天 07:00。
- 增量：`mem.sync_state(''conv'')` 存最后 `updated_at`；文档按 `path + hash` 覆盖。
- 失败处理：单次失败不阻塞下次；连续失败 3 次就在摘要里写一行告警。
- 切换远程：脚本读 `MEM_PG_DSN`，本机默认 `postgresql://postgres:postgres@127.0.0.1:5432/mem`；
  跨机共享时指向 `pdb-pg` 的 `mem` 库。本机 PG 只做缓存，不作为唯一副本。

## 4. 检索协议（带硬预算）

### 4.1 顺序

1. `recall.mjs "<问句>"` —— 先查决策和事实（L1）。
2. `history.mjs "<问句>"` —— 再查会话（L2）。
3. `zhishu.mjs "<问句>"` —— 业务数据（L3）。
4. 都没有，才说「库里没有」，并补一句检索链路自检结果。

### 4.2 预算

| 层 | 读什么 | 上限 |
|---|---|---|
| L0 | 常驻指针（SOUL/AGENTS/SKILL 摘要） | ≤ 200 行 |
| L1 | 决策/事实命中 | 最多 10 条，每条 ≤ 200 字 |
| L2 | 会话命中 | 最多 5 条，每条只取标题+时间+片段 |
| 总计 | 一次回答引用的记忆 | ≤ 2000 字，超过就只留结论和链接 |

超过预算时：先给结论，再给「依据文件路径 / conversation id」，不要整段复述。

### 4.3 引用

回答里出现「以前定过」时，必须带一个可核对的定位：
`decisions/20261110-xxx.md` 或 `omnihist show <conversation-id>`。
没有定位就不许说「你之前说过」。

## 5. 工具合规契约（写进每个工具的技能）

每个工具在问用户之前，必须先过一遍：

1. 这个问题是不是「用户自己的事实/决策/路径/账号/偏好」？
2. 是 → 先跑 `recall` → `history` → `zhishu`。
3. 命中 → 直接用，并带定位；不命中 → 才问用户。
4. 任务结束 → 有新决策/新流程/新文件，必须 `capture.mjs` 落库。

反例（禁止）：
- 「请把仓库路径/数据库账号给我」——先查库。
- 「我不知道你之前怎么定的」——先查 `recall --history`。
- 「聊天记录太长，我看不了」——用检索，不要整段读。

## 6. 摘要与瘦身

- 每日摘要：新增会话数、新决策标题、新文件、失败项；写 `state/digests/YYYY-MM-DD.md`。
- 每周摘要：把 7 天摘要压成 10 行，旧摘要归档，不删除。
- 会话原文保留 180 天；超过后只保留摘要和 `conversation id`（原文可由用户手动导出）。
- `mem.conv.snippet` 永远 ≤ 300 字，防止索引本身变大。

## 7. 落地阶段

| 阶段 | 内容 | 状态 |
|---|---|---|
| P1 | omnihist 定时 sync + 每日摘要 | 本轮做 |
| P2 | `mem.doc` + `mem.conv` 本机 PG 同步 | 本轮做 |
| P3 | 切到 `pdb-pg` 的 `mem` 库，跨机共享 | 待做 |
| P4 | 向量/混合检索（BGE-M3 + pgvector） | 待做 |
| P5 | 反馈闭环（命中/未命中写回，自动补摘要） | 待做 |

## 8. 排障清单

- 症状：工具问用户要已有信息 → 查 `history.mjs` 是否有命中；没命中先看 omnihist 最后同步时间。
- 症状：`history.mjs` 报没有库 → `omnihist sync` 一次。
- 症状：同一决策两个版本 → 以 `decisions/` 最新 `date` 为准，旧记录用 `supersede:` 标记。
- 症状：上下文被撑爆 → 只取 L1 结论 + L2 片段，全文用 `show` 按需看。
', 'b3b97af24f3c63c5', now(), 'public');
insert into mem.preset_registry (key, kind, ref, group_name, note, updated_at) values ('preset:presets/flow/docs/shared-memory.md', 'doc', 'presets/flow/docs/shared-memory.md', 'flow', 'seed', now());
insert into mem.doc (path, kind, title, body, hash, updated_at, visibility) values ('presets/flow/docs/task-registry.md', 'preset', '可携带的定时任务', '# 可携带的定时任务

> 2026-11-13 · 内核方法文档
> 解决的问题：卸载 WorkBuddy 或换 AI 工具后，原来那些定时任务跟着消失，得凭记忆重建。

## 1. 思路

每个工具自己的调度器继续负责“什么时候跑”，但任务的**定义**统一存一份：

```
WorkBuddy automations ─┐
OpenMausBot routines  ─┼─▶ PG16 mem.task ─▶ state/tasks/tasks.json + TASKS.md
Windows 计划任务      ─┘
```

任务定义包括：名称、完整指令、计划、状态、目标目录、下次运行时间。
换工具时，任何一个 AI 读 `TASKS.md` 就能在目标工具里按原样重建。

## 2. 表结构

```sql
create table mem.task (
  id text primary key,          -- source:external_id
  source text not null,         -- workbuddy / openmausbot / windows / manual
  external_id text not null,
  name text not null,
  instructions text not null,   -- 原样保存，不截断
  schedule_type text not null,  -- cron / interval / weekly / rrule / windows
  schedule text not null,       -- 人能读的表达式
  status text not null,         -- enabled / paused / unknown
  next_run_at timestamptz,
  last_run_at timestamptz,
  target text not null,         -- 目录 / 模型 / bot
  raw text not null,            -- 原始 JSON，便于回滚
  hash text not null,
  updated_at timestamptz not null default now()
);
```

## 3. 采集器

| 来源 | 读取位置 | 映射 |
|---|---|---|
| WorkBuddy | `~/.workbuddy/workbuddy.db` 的 `automations`（排除 `deleted_at`） | `rrule` / `scheduled_at` → schedule；`ACTIVE`/`PAUSED` → status |
| OpenMausBot | `~/.openmausbot/routines.json` 的 `routines` | interval/cron/weekly/daily/once → 可读计划 |
| Windows | `Get-ScheduledTask`，只看 `ai-native-*` / `zhishu-*` / `OpenMausBot*` | Trigger + Action → schedule/instructions |

命令：

```bash
python scripts/tasks.py import-all     # 三个来源都采
python scripts/tasks.py list
python scripts/tasks.py export         # 写 state/tasks/
```

已挂进 `scripts/sync-all.ps1`，每小时随会话同步一起刷新。

## 4. 换工具怎么恢复

1. 打开 `state/tasks/TASKS.md`（或 `tasks.json`）。
2. 找要带走的任务，保留 `name`、`schedule`、完整 `instructions`。
3. 在目标工具里新建同名任务：
   - OpenMausBot：把 instructions 原文作为自动化指令，计划按 `schedule` 填。
   - WorkBuddy：新建 Automation，粘贴 instructions，计划按 rrule/时间填。
   - 其他工具：没有调度器就交给系统计划任务，或让 AI 每次会话读取 `TASKS.md` 自行判断。
4. 恢复后在原工具删除旧任务，避免双跑。

自动恢复暂不开放：写入别人的调度器需要各工具自己的 API 与授权，贸然创建会造成重复执行。当前是“定义可携带、创建由 AI 辅助”。

## 5. 边界

- `mem.task` 和 `state/tasks/` 含个人路径、项目指令，**只存在私有语料库和本机 PG，禁止提交到公开仓库**。
- 指令里如果出现令牌、密码，先脱敏再入库；采集器不主动读环境变量。
- 任务注册表只做备份与迁移，不代替各工具的调度器，不保证“下次运行时间”跨工具一致。

## 6. 当前状态

- 2026-11-13 首次采集：23 条任务（WorkBuddy 1、OpenMausBot 18、Windows 4）。
- 导出文件：`state/tasks/tasks.json`（约 40KB）、`state/tasks/TASKS.md`（约 40KB）。
- 飞轮自检已加入任务清单新鲜度检查（>26h WARN）。
', '8189ab2aafa251b4', now(), 'public');
insert into mem.preset_registry (key, kind, ref, group_name, note, updated_at) values ('preset:presets/flow/docs/task-registry.md', 'doc', 'presets/flow/docs/task-registry.md', 'flow', 'seed', now());
insert into mem.doc (path, kind, title, body, hash, updated_at, visibility) values ('presets/flow/docs/zhishu-search.md', 'preset', '智枢检索：推文、案例、协调、对话', E'# 智枢检索：推文、案例、协调、对话

kernel 现在多了一个检索入口，查的是智枢的业务数据，不是 Markdown 语料。

## 服务

```bash
cd <repo>\\search
python run.py
```

默认 `http://127.0.0.1:8765`，同时提供 REST 和 MCP。

## 直接提问（推荐）

kernel 装好后，用户只需要问，例如「养生药膳有哪些」「我以前在哪说过 eSIM」。
agent 按 `SKILL.md` 的问题路由表自动选 `recall.mjs` / `history.mjs` / `zhishu.mjs`，
不需要用户先敲命令。`zhishu.mjs` 发现服务没起来会自动拉起 `run.py`。

## 命令行

```bash
node scripts/zhishu.mjs "eSIM 怎么开"
node scripts/zhishu.mjs "决策" --json
```

## 覆盖

- X 推文 19,793 条
- 内容库 21,216 条
- CMS：文章 60、知识 88、功能 105、医生 14、商品 12、AI 问答 98、体质题 60
- 案例 1,907 × 2
- 协调库：思路 / 方案 / 任务 / 决策
- AI 工具对话 2,481 个会话（omnihist）

## MCP

```bash
claude mcp add --transport http zhishu-search http://127.0.0.1:8765/mcp
```

工具：`search`、`get_document`、`stats`、`chat`。

## 和 history / recall 的分工

| 问什么 | 用哪个 |
|---|---|
| 我以前说过/定过什么 | `recall.mjs --history` |
| 我在哪个 AI 工具里聊过 | `history.mjs` |
| 智枢里哪条推文/案例/素材 | `zhishu.mjs` |
| 结构化统计（曝光、分类、时间） | 直接 SQL，不走检索 |

MySQL 5.7 还没接，计划先只读、再迁 PG16。详见 `zhishu/search/PLAN.md`。
', '22885c34b6ed7789', now(), 'public');
insert into mem.preset_registry (key, kind, ref, group_name, note, updated_at) values ('preset:presets/flow/docs/zhishu-search.md', 'doc', 'presets/flow/docs/zhishu-search.md', 'flow', 'seed', now());
insert into mem.doc (path, kind, title, body, hash, updated_at, visibility) values ('presets/flow/kernel/cadence.md', 'preset', '内核 · 节律（cadence）', '# 内核 · 节律（cadence）

> 记录本身不产生复利，**被读过的记录**才产生。节律是硬约束：不产出规定字段视为未完成。
> 所有 review 文件都是派生物（`reviews/`），可以删除重建；但重建时的输入只有语料，不得凭对话记忆补写。

## 触发语（用户直接说，AI 照做）

| 说 | 做 |
|---|---|
| 「日报」「今天结束」 | daily |
| 「周复盘」 | weekly |
| 「月度审计」「这个月我哪里错了」 | monthly |
| 「季度编译我」「重建 self 包」 | quarterly |
| 「备份演练」 | 恢复演练（见 quarterly 第 5 步） |

---

## 日（30 秒，成本必须近零）

1. 倾倒：任意槽位，一条或多条。
2. AI 归档：分类、补 front matter、把实体/决策/数字落到各自目录（幂等，按业务键合并）。
3. 日报（可选，只在用户要求时生成）`reviews/daily/YYYY-MM-DD.md`：
   - 今日事实（≤3 条，带 id）
   - 与昨日的一条差异
   - `next_action:` 唯一动作
   - 不加评语、不做情绪分析、不写"你该养成这个习惯"这类话。

## 周（15 分钟）

输入：过去 7 天 inbox 全部块 + 本周 decisions/metrics 变更。
输出 `reviews/weekly/YYYY-Www.md`：

```markdown
## 模式（重复出现 ≥2 次的行为或说法）
- <模式> — 证据：[[id]]、[[id]] — 等级：A/B
## 偏差（我说的与我做的不一致处）
## 被削弱 / 被验证的判断
## 未处理（我回避了什么，列具体条目）
## 待补（缺关键字段的决策）
next_action: <单一动作> by <日期> check: <可观测指标>
```

硬约束：
- 每个模式必须能回指至少 2 个 id。**没有证据的模式不许写**。
- 必须更新涉及到的 `entities/`（追加观测，不重写判断）。
- 周报长度上限 40 行。超了就说明在写作文，不是在蒸馏。

## 月（30 分钟）· 信念审计

输入：本月 4 份周报 + `beliefs/` 全表 + 到期（`review_on ≤ 今天`）的决策。
输出 `reviews/monthly/YYYY-MM.md`：

1. **决策台账**：到期决策逐条 `outcome` 回填；被推翻的标 `status: overturned`。
2. **被推翻的信念清单**（本节是月审的核心，必须存在，哪怕为空并写明"本月无"）：
   - 推翻了几条 → 推翻本身计为产出，写进 `artifacts/`。
   - 每条：原 claim、置信度变化、触发证据 id。
3. **新假设**：从模式里提出的、可证伪的新 belief 草稿（待用户确认后入库）。
4. **数字面板**：本月 metrics 的关键变化（只做趋势描述，不做因果断言，标 `inferred`）。
5. `next_action:` 唯一动作。

## 季（60-90 分钟）· self 包编译 + 备份演练

输入：全部语料。
输出 `packs/self/pack.md`（**真相源，不删**），按模型包契约编译：

1. 从实际记录中抽 5-9 个"我真实在用的心智模型"（不是我想用的）。每个必须：
   - 一句话 + 证据（≥3 个 id，等级 A 优先）+ 应用条件 + **失效条件与反例**。
2. 决策启发式清单（从我实际怎么决定里归纳，不是从愿望里）。
3. 与上季 self 包的 **diff 段落**：新增 / 删除 / 置信度变化 / 被推翻。第一版写"无历史可比"。
4. 冲突记录：self 包与已装外部包的分歧（`conflicts:`）。
5. **恢复演练**：把仓库 `git clone` 到临时目录，跑 `SKILL.md` 协议四的全部 grep 配方，
   确认可读、可检索。演练结果写一行进 `reviews/quarterly/`。**没做过恢复演练的备份不算备份。**
6. 清理：`reviews/` 可整目录删除（内容已蒸馏进 beliefs/self 包）；语料永不清理。

## 年（可选）

- 把全年 self 包的 diff 串起来 → "我的认知变化曲线"。
- 检查 schema 与内核版本是否需要升级；语料迁移只允许向后兼容。

---

## 节律失效的处理

- 连续两周没做周复盘 → 不要补历史复盘，直接从本周开始；同时把 inbox 里的空档如实记为
  `gap: 2 weeks`。**如实记录断档比伪造连续性更有价值。**
- 如果某条节律每次都产不出有效内容（例如周报连续 4 周全是"无模式"），本协议支持**降低频率**
  （周→双周），而不是放弃。记录频率服从语料密度。
', '0cdd91486820b69a', now(), 'public');
insert into mem.preset_registry (key, kind, ref, group_name, note, updated_at) values ('preset:presets/flow/kernel/cadence.md', 'doc', 'presets/flow/kernel/cadence.md', 'flow', 'seed', now());
insert into mem.doc (path, kind, title, body, hash, updated_at, visibility) values ('presets/flow/kernel/capture.md', 'preset', '内核 · 采集协议（capture）', '# 内核 · 采集协议（capture）

> 目标：让一个从没做过笔记的人在**第 30 天还在记录**。所有设计服从这个目标。

## 20 秒规则

一次倾倒超过 20 秒，就是这套系统的缺陷，不是用户的缺陷。
- 不追问细节。缺字段就留空，归档时由 AI 补 `待补：…` 一行提示，**最多提示一次**。
- 不要求选分类、不要求打 tag、不要求填模板。分类是 AI 的活。
- 不做修辞、不做纠错、不做总结性提问（"所以你的感悟是什么"= 禁止）。

## 单一入口

**写入只走一个入口**：`scripts/capture.mjs`（内核提供，零依赖）。它负责算 id、选分片、
隐私路由、追加块，并重建派生索引。手写 front matter 往 inbox 里塞是常见错误来源（id 撞车、
secret 漏进 git），所以入口收敛成一个。

分片规则：**按月 × 工具**，检索按 `inbox/*.md` 一视同仁。

```
inbox/2026-11.md               # 单工具/agent 手写（默认）
inbox/2026-11.cursor.md        # 多工具并发，一个工具一个分片，互不覆盖
inbox/2026-H2.md               # 旧库的半年一文件：继续被识别，不迁移、不重排
```

追加到文件末尾，一条一个块，块首是 front matter。
**永不重写、重排、删除历史块**；写错了就追加一条更正块并 `refs` 原块。
理由：历史块的完整性就是证据等级的一部分。

`--priv secret` 由 capture 直接路由进 `secret/`，其它目录只留指针块——
因为 `.gitignore` 只排除整个 `secret/` 目录（见「隐私分级」）。

## 会话写回义务（chat-writeback，AI 原生会话专用）

**目标是"避免遗忘"：任何没被写回的事件日志，等于这个结论从未发生过，下次会话必然重做。**

1. **每次会话结束前**，AI 必须把本次的：关键提问、自己的判断与结论（含被用户否决的版本）、
   落盘动作清单、**未决事项（待办遗留）**，以 e 编号块追加进当期 `inbox/` 文件（块首 front matter，
   `refs` 指向产生它的实体/工件）。**写入用 `scripts/capture.mjs`**，不要手拼 front matter。
2. **重要思考不需要等用户开口**：会话过程中一旦 AI 做出"会影响后续行为"的判定
   （定稿/边界/车道/铁规/术语/命名约定），当场写回，不等收尾——防止会话中断丢失。
3. **会话冷启动顺序**：`目录.md`（分域导航）→ 相关分域旗舰 → `scripts/recall.mjs "上次定过什么"`
   → `inbox/` 最近 3 块 → 干活。缺了这步就接不上上一次的上下文，等于遗忘。
4. **写回≠改写**：结论后来变了，追加新块并 `refs` 旧块（如新结论推翻旧结论，
   标 `supersede: [[e-旧]]`），历史永远不动。
5. 写回不宜超过会话总轮数的体量；一句话判定的归 e 块，大块产出的直接建完工件文件再在 e 块里 `refs`。

## 8 个槽位（slot）

每天愿意填几个就填几个，一个也行。`slot` 字段用下列值：

| slot | 提示语 | 为什么存在 |
|---|---|---|
| `changed` | 今天什么变了（外部事实） | 世界发生了什么，不是我怎么想 |
| `decided` | 今天决定了什么（含放弃的决定） | 决策是最可复利的记录 |
| `misjudged` | 我今天判断错了什么 | 唯一能直接提升认知的槽位 |
| `avoided` | 我回避了什么 | 回避是行为的最强信号，通常不会出现在任何总结里 |
| `body` | 身体 + 一个数字（睡几小时/体重/支出） | 地基；数字进 metrics |
| `learned` | 今天学到的一句话（带来源） | 知识边界的可测量增量 |
| `next` | 明天唯一动作 | 把记录接到执行 |
| `free` | 自由倾倒 | 情绪、灵感、无结构内容 |

**冷启动指令**（AI 在用户说"不知道记什么"时使用，一次只问一个）：
> 今天有没有一件事，是你原本预计会不同地发生的？

## 多通道

任何通道最终都落成一条 Event + 可选原件：
- **口述/语音**：转写原文直接进 Event 正文，标 `source: voice`。
- **截图**（账单、体检、聊天记录、屏幕时间）：原件进 `attachments/YYYY/`，Event 留摘要 + 路径。
- **批量导出**（手环、银行 CSV、微信记录）：先转成 Markdown 一行一观测进 `metrics/`，
  原始文件留 `attachments/imports/`，并记一条 `type: event, slot: free` 说明来源与时间范围。
- **别人的话**：进 `learned`，必须带 `source:` 与证据等级；未证实的标 `verified: false`。

## 隐私分级（写死在协议里）

- 缺省 `priv: private`：进本地私有 git。**备份的前提是它在你自己的私有仓库里**，
  public 远端与 `priv != private` 冲突时，先修远端。
- 默认降为 `secret`（绝不进版本库）：可识别的第三方身份信息、性、精神或传染病诊断、
  身份证件与账号、精确住址、雇主未公开的敏感内部信息。其他健康趋势数字（睡眠、体重、体脂、支出）
  默认 `private`，用户可显式升级。
- **位置规则**：`secret/` 目录整体被 .gitignore 排除；散落在 inbox 里的 `priv: secret` 块不会被自动排除。
  所以 secret 内容只写在 `secret/` 下，其它地方留 `refs: ["[[sec-NNN]]"]` 指针 + 一句非敏感描述。
- 用户可以随时升/降级，AI 不劝阻、不解释、不评论。
- 记录不等于同意发布：任何 private/public 内容被用于对外产出前，必须逐条单独确认。

## 反羞耻条款

- inbox 是永久私密区。AI 在归档时**不得**加入评价性语言（"你应该…""这不健康"）。
- 不做 streak、不做打卡焦虑。中断 5 天回来时，第一句是"从哪一天开始补都行"，不是"你断了 5 天"。
- 补录用 `date` 字段写实际发生日期，`recorded: 今天` 分开记，避免污染时间线。

## 冷启动时间表（防止一上来搭大系统）

| 周 | 允许写入 | 不允许 |
|---|---|---|
| 1-2 | 只有 `inbox/` | decisions / beliefs / reviews 全部禁止 |
| 3 | 加 `metrics/`（≤3 个指标） | beliefs |
| 4 | 加 `decisions/` | 索引、向量、插件、自动化脚本 |
| 8 | 加 `beliefs/`、第一次周/月复盘 | 迁移工具、云端同步 |
| 12+ | 建 `packs/self/`、装第一个外部包、可选 SQLite FTS 索引 | — |

第 12 周之前主动提议引入数据库/向量/RAG 工具的，视为违反本协议。
理由：语料不足 200 条时，检索层的收益小于维护成本，且会让用户误以为"搭好系统=开始沉淀"。
', '72f65172b647e1c1', now(), 'public');
insert into mem.preset_registry (key, kind, ref, group_name, note, updated_at) values ('preset:presets/flow/kernel/capture.md', 'doc', 'presets/flow/kernel/capture.md', 'flow', 'seed', now());
insert into mem.doc (path, kind, title, body, hash, updated_at, visibility) values ('presets/flow/kernel/coord.md', 'preset', '内核 · 多智能体协作流水线', '# 内核 · 多智能体协作流水线

> 这条只管结构：一件事从「想法」走到「人确认」，中间谁拿锁、谁写方案、谁执行、卡在哪。
> 不含某个人的偏好，也不绑定某个工具。

---

## 1. 五段状态机

**一句话**：思路不是任务，任务不是决策，各自有各自的状态，不许混成一张表。

| 段 | 载体 | 谁推进 | 状态 |
|---|---|---|---|
| 思路 | `idea` | 人写，agent 认领 | `open → planning → planned → executing → review → accepted`（失败分支 `needs_info`） |
| 方案 | `plan`（思路的子表，带版本） | 认领思路的 agent | `active / superseded` |
| 执行 | `task`（可拆多张，挂 `idea_id`、`plan_id`、`step_no`） | 任意 agent 抢 | `pending / running / blocked / done / failed / cancelled` |
| 决策 | `decision`（可挂 task 或 idea，带推荐与方向） | agent 写，人答 | `pending / answered / cancelled` |
| 确认 | 思路上的 `confirmed_by / confirm_note` | 人 | `accepted / needs_info` |

**怎么用**：能直接干的，跳过思路直接开卡；要拆解的，先思路后任务。
一张卡只能挂一个思路，一个思路可以有多版方案，只有 `active` 那版生效。

**失效条件**：一次性、五分钟能做完的事不需要走五段，直接做。

---

## 2. 一段只有一个 owner

**一句话**：同一时刻，一个执行单元只能有一个 agent 持有租约。

**怎么用**：抢用 `for update skip locked`，写 `owner + lease_until`；干活期间定期续租；
租约过期由回收器退回或判失败。推理过程不落库，落库的只有「谁、什么时候、拿走哪一段」。

**失效条件**：纯并行、互不写同一份产物的任务可以各自开卡，不必强行串行。

---

## 3. 亲和度优先于绝对优先级

**一句话**：先让 agent 接着做自己上次的项目，再谈谁的号小。

**怎么用**：取卡时排序为 `(项目 == 该 agent 上次项目) desc, priority asc, id asc`。
理由是切换项目的隐性成本（重新读上下文、重新建心智模型）常比优先级差更大。
要退回纯优先级，显式关闭亲和度。

**失效条件**：某项目长期没人接、或亲和度让高优任务饿死时，关掉亲和度，或给高优任务单独开一条队列。

---

## 4. 决策是接力，不是对话

**一句话**：agent 不会守着数据库等回答；它写完决策就结束这一轮。

**怎么用**：卡住 → 写 `decision`（问题、选项、推荐、方向）→ 任务置 `blocked` → 本轮结束。
人答完 → 决策 `answered` → 任务回 `pending` → 下一轮谁抢到谁接着干。
答案要写进事件流水，下一轮的 agent 从事件里读到，而不是靠上一轮的对话记忆。

**失效条件**：需要秒级响应、或需要多轮追问的，别用接力，改成常驻会话。

---

## 5. 完成与人确认是两件事

**一句话**：`done` 是执行者说的，`accepted` 是人说的，两者不能互相代替。

**怎么用**：`done` 必须带证据（验收清单逐条 PASS + 提交哈希或产出路径）。
所有执行卡清空后，思路自动进 `review`；人在页面上确认 `accepted`，或写补充退回 `needs_info`。
退回时不清空历史，方案升版本，旧版标 `superseded`。

**失效条件**：纯内部、无外部影响的小改动可以让执行者直接结，不设人确认。

---

## 6. 页面写库 ≠ AI 立刻动

**一句话**：agent 是被唤醒的，不是守着数据库的；页面写入和它开始干活之间有一个认领周期。

**怎么用**：默认接受「最多等一个心跳周期」。要秒级，就在写入后再触发一次唤醒，
但别把「已写入」当成「已开始」，更别当成「已完成」。

**失效条件**：有事件推送通道时，这条可以收紧到秒级。

---

## 7. 统一流程：四段流转（思路 → 决策 → 任务 → 检查表）

**一句话**：库是唯一真相，聊天不算；四段各有自己的落库判据，没落库的那段等于没发生。

**证据等级**：B（2026-11-11 一次积压复盘的自述记录：两个执行方在需要拍板时只在对话里说一句，
七张卡在等待队列里躺了约 15 小时。这是复盘叙事，不是埋点实测）。
**推翻条件**：若连续四周巡检显示「没落库、事后仍被正确处理」的比例过半，说明对话本身够用，
这条的强制力降级为提醒。

**与第 1 节的关系**：四段是五段状态机的执行面——思路落 `idea`，决策落 `decision`，
任务落 `task`，检查表对应人验收那一环（状态机里的确认）。方案仍按版本挂在思路上。

### 7.1 四段与「算完」判据

| 段 | 谁写 | 落到哪 | 什么时候算完 |
|---|---|---|---|
| 思路 | 提需求的人 | `coord_idea` | 有 plan，且 plan 已拆成卡 |
| 决策 | 执行方提，用户拍 | `coord_decision` | `state=answered` 且 `answer` 非空 |
| 任务 | 拆解的人 | `coord_task` | `state=done` 且有回执路径 |
| 检查表 | 执行方 | `coord_delivery` | `verified_at` 非空 |

表名是逻辑名。实际 DDL、视图与 CLI 住在执行方仓库，不进内核——内核零依赖、不含数据库，
这里只规定字段语义与「算完」的判据。

### 7.2 四条铁律

1. **要人拍板的事，当场写成决策**：不许自己拍板，也不许只留在对话里。写完就是 `pending`，等用户。
   **没写进库 = 没提过**，它会被忘掉。
2. **任务必须有 brief 路径和验收命令**：缺任何一个就置 `blocked`，不许凭标题开工。
3. **交付必须带检查表**：改了什么、怎么验、期望输出。验收由用户或上级跑，执行方自述不算。
4. **一个项目一个执行方，不跨项目抢活**：归属表由执行方仓库维护，内核只规定「不抢」这一条。

每段结束都要落库：想法 → 决策 → 卡 → 回执。只活在对话里的一律视为没发生。

### 7.3 写库与巡检各只有一个入口

任何执行方、任何工作目录，写库只走一条命令：

```bash
node <执行方仓库>/coord-write.mjs <decision|task|delivery|list> --project <项目> ...
```

入口路径登记在执行方仓库的 `AGENTS.md`；内核只要求三件事：子命令固定、参数命名固定、
缺库时非 0 退出并说清原因。这份实现不随内核发布（它连数据库，违反「零运行时依赖」）。

巡检同理：`coord-sweep.mjs` 一次列出「想法没拆解 / 决策没过 / 任务没开工 / 交付没验收」四类积压，
口径固定、实现外置。**判据**：四类积压里任何一类连续两天非空，就当流程断了处理，不当繁忙处理。

**失效条件**：一次性、五分钟能做完的事，做完并落一条回执即可，不必走四段；
纯本地、无外部影响的小改动，验收可以由执行方按检查表自己结。
', 'd4eb9b43300f77d6', now(), 'public');
insert into mem.preset_registry (key, kind, ref, group_name, note, updated_at) values ('preset:presets/flow/kernel/coord.md', 'doc', 'presets/flow/kernel/coord.md', 'flow', 'seed', now());
insert into mem.doc (path, kind, title, body, hash, updated_at, visibility) values ('presets/flow/kernel/principles.md', 'preset', '内核 · 结构件（person-agnostic）', '# 内核 · 结构件（person-agnostic）

> 这里是**中立内核**：只有处理信息的结构，不含任何人的立场、价值观或结论。
> 具体内容（某人怎么看世界）来自 `packs/<slug>/`。内核可以批评任何包，但不取代任何包。

每条结构件都是可执行的检查，不是口号。每条都带**失效条件**：不满足适用条件时，这条必须被跳过。

---

## 1. 证据分级（A/B/C）

**一句话**：任何断言都要带来源等级；等级决定它能承重多少。
- **A** 原始可核验：本人原文/原件/实测数据，可回看。
- **B** 转述署名：有明确出处的转录、二手记录，可转述，不作逐字引。
- **C** 摘要与推断：搜索摘要、评论、记忆、AI 推断。只作语境，不建模。

**怎么用**：写 belief / pack 模型 / 决策依据时，先标等级。C 级材料不能单独支撑一个决策；
只有 C 级材料的包标记 `low-evidence`，不得进入顾问团。
**对自己的语料同样适用**：实测记录=A，自述无记录=B，记忆与 AI 推断=C。用同一把尺子量名人和量自己。
**失效条件**：纯粹的主观偏好、审美、价值排序不要求证据等级——它们不是事实断言，标 `kind: preference` 即可。

## 2. 可逆性优先（one-way / two-way door）

**一句话**：先判断决定能不能撤销，再决定花多少时间想它。
**怎么用**：可逆 → 30 分钟内定，错了改；不可逆或撤销成本极高 → 强制进入探图（#3）+ 最坏值（#5）。
**失效条件**：有些"看似可逆"的选择会累积成不可逆（信用、健康、关系信任、时间窗口）。
标记 `reversibility: unverified` 时按不可逆处理。

## 3. 先探图，后下注

**一句话**：信息盲区里不允许拍板，只允许"暂缓"。
**怎么用**：列出这个问题需要哪些独立信息源，最小样本量默认 ≥3（买房类可 100 套、职业类可 10 个从业者）。
未达标 → 结论只能是"暂缓 + 本周做哪三件事把图开大"。
**失效条件**：探图本身变成拖延症时（超过 2 周无进展），必须强制下注一个"可逆的小注"来产生信息。

## 4. 可控变量清单

**一句话**：先把 100% 可控的动作列出来，再谈外部条件。
**怎么用**：分三栏：可控 / 可影响 / 只能承受。讨论和行动计划只允许在前两栏里分配时间。
**失效条件**：不能用来否定真实存在的系统性约束、疾病或外部侵害；"只能承受"栏要如实写出来，
不许因为不可控就不写。

## 5. 最坏值与可承受性

**一句话**：不看最好收益排序，先看最坏结果能不能活。
**怎么用**：写出最坏结果、发生路径、承受成本。不能承受 → 改方案，不是改预期、不是降低焦虑。
**失效条件**：对无法量化最坏值的事（丧亲、健康突发），改用"缓冲金 + 响应时间"两个代理指标。

## 6. 机会成本必列

**一句话**：每一个"做"都是另一个"不做"。
**怎么用**：决策文件必须有 `cost_of_not`：选 A 时你放弃了什么、什么时候会后悔。
**失效条件**：零成本、五分钟以内的选择不需要（不要为小事制造填表负担）。

## 7. 可证伪的自我

**一句话**：信念没有推翻条件，就还不是信念，是偏好。
**怎么用**：`beliefs/` 每条必须有 `f falsifier:`（什么样的证据会让我改）和 `confidence`（0-1）。
月度审计必答：本月哪条信念被验证、哪条被削弱、哪条被推翻。**被推翻是资产**，计入产出。
**失效条件**：价值排序与身份认同不强制可证伪（标 `kind: preference`），但必须允许自己改写。

## 8. 记录≠事实，读不到=不存在

**一句话**：AI 读不到的东西对个人而言等于没发生；AI 写下的推断不等于用户的事实。
**怎么用**：所有推断标 `inferred`，写入 beliefs 前需用户确认措辞。重要事实回指 `attachments/` 原件。
**失效条件**：有些东西不该被记录（他人隐私、无法同意的信息）。这类**允许永久不入库**，不视为缺陷。

## 9. 收敛到一个可检查的动作

**一句话**：复盘不出动作，就只是娱乐。
**怎么用**：日/周/月/季每一份 review 的最后一行必须是：`next_action: <单一动作> by <日期> check: <可观测指标>`。
**失效条件**：纯粹的哀悼、休息、无目的记录允许 `next_action: none`，但一周内不得连续三次。

## 10. 交叉与分歧表

**一句话**：多个模型套同一问题时，输出分歧，不输出平均。
**怎么用**：顾问团模式下，逐包给出结论，再单列"它们在哪里冲突、为什么冲突"，最后由用户拍板。
禁止把互相矛盾的框架糊成一段正确的废话。
**失效条件**：只有一个适用包、或问题落在某包的适用边界外时，直接说明"这个包对此没有有效结论"。

## 11. 数字可核验才允许引用

**一句话**：真实 > 完美；不确定的数字先查证，查不到就不写数字。
**怎么用**：语料里出现的数字必须能回指 metrics 或 attachments；口述、记忆、二手转述的数字标 `verified: false`。
**失效条件**：模糊表达（"两周左右"）允许无引用，但不得伪装成测量结果。

## 12. 执行前提一票否决

**一句话**：地基不足时，结论降级为"待条件满足"，而不是"不行"或"硬上"。
**怎么用**：任何需要长期执行的决策，先检查三类前提——身体与睡眠、现金流缓冲、注意力余量。
任一前提明显不足 → 决策文件 `status: blocked-on-precondition`，并列出补齐动作。
**失效条件**：这是结构性检查，不是医学或心理诊断。涉及具体健康或心理症状时，停止推断并转介专业帮助。

---

## 内核如何批评模型包

内核不允许被包反向覆盖。当某个包的启发式与上面的结构件冲突（例如包主张"永不认错"，
而 #7 要求可证伪），**结构件优先**，并在该包的 `conflicts` 段落记录这一冲突。
这是"框架中立"的技术含义：框架提供裁判规则，不提供裁判结论。
', 'd469e66375d4bee9', now(), 'public');
insert into mem.preset_registry (key, kind, ref, group_name, note, updated_at) values ('preset:presets/flow/kernel/principles.md', 'doc', 'presets/flow/kernel/principles.md', 'flow', 'seed', now());
insert into mem.doc (path, kind, title, body, hash, updated_at, visibility) values ('presets/flow/kernel/record-types.md', 'preset', '内核 · 记录类型与字段（schema v0.1）', '# 内核 · 记录类型与字段（schema v0.1）

> 语料的六类一等公民。字段写在 front matter 里（YAML），正文自由。
> 只做**向后兼容**追加：新增字段不得让老记录失效。

## 通用字段（id/type/date/topic/priv 必填，其余可空）

```yaml
id: 20261011-buy-house        # YYYYMMDD-slug，全局唯一
type: event|entity|decision|belief|artifact|metric
date: 2026-10-11
topic: [money, career]        # 小写，单数，用 / 分层：career/switch
priv: public|private|secret   # 缺省 private
refs: ["[[20261003-negotiation]]", "pack:munger@0.1.0"]
```

**类型差异**（模板已按此实现）：
- `Entity` 用 `created` / `updated`，不用单个 `date` 表示内容时间。
- `Belief` 用 `sources` 承担反链职责（等价于 refs）。
- `Metric` 台账豁免 `confidence` / `review_on`；其 `date` 是台账建立日，观测日期写在正文行内。
- 主题一律用 front matter 的 `topic:` 列表，不用 `#` 井号标签。

- `priv: public` 可用于生成对外内容；`private` 进本地私有 git；**`secret` 不进日报、不进检索索引、不进 git**。
- **secret 的位置规则**（重要）：`.gitignore` 只排除整个 `secret/` 目录，不会识别散落在 inbox 里的
  `priv: secret` 块。因此**secret 内容只能写在 `secret/` 目录下**，其它目录只允许留一行指针块
  （`refs: ["[[sec-017]]"]` + 一句非敏感描述）。
- `refs` 用 `[[id]]` 反链；跨仓库引用用 `pack:<slug>`。
- 布尔类字段统一用 `verified: true|false`、`status: <枚举>`，不要留空表示假。

---

## 1. Event（`inbox/`）

倾倒入口。**追加，不改写历史块。**

```yaml
id: 20261011-e12
type: event
date: 2026-10-11
slot: changed|decided|misjudged|avoided|body|learned|next|free
topic: [health/sleep]
priv: private
refs: []
source: text|voice|screenshot|import
```
正文：一到五行，原话优先，不修辞。有原件时正文只留摘要 + `file: attachments/2026/xxx.jpg`。

## 2. Entity（`entities/`）

人、组织、项目、资产、地点。**一个实体一页，观测追加不新建。**

```yaml
id: ent-zhangsan
type: entity
kind: person|org|project|asset|place
name: 张三
topic: [work]
priv: private
```
正文：`## 事实`（带日期与证据等级）/ `## 我的判断（inferred）` / `## 交互记录`（倒序追加）。
他人隐私默认 `priv: secret`；不记录未经同意的第三方信息。

## 3. Decision（`decisions/`）

```yaml
id: 20261011-buy-house
type: decision
date: 2026-10-11
question: 要不要在 X 城市买房
reversibility: one-way|two-way|unverified
confidence: 0.6
status: pending|decided|blocked-on-precondition|done|overturned
sources_opened: 3        # 探图数量，默认要求 >=3
samples: 12              # 实际样本（看了几套/聊了几人）
packs_consulted: [munger, self]
worst_case: 现金流锁死 18 个月，机会成本是放弃 Y
tolerable: false
cost_of_not: 继续租房，放弃学区与装修自由，保留迁移能力
review_on: 2027-04-11
```
正文：可控变量三栏 / 预演失败（这决定一年后失败了，最可能因为什么）/ 分歧表 / 结论与单一动作。

## 4. Belief（`beliefs/`）

**只放用户自己的认知。** 借来的框架通过 `refs: pack:<slug>` 关联，不写进这里。

```yaml
id: bel-023
type: belief
claim: 我在deadline前48小时的产出质量高于长期项目
kind: observation|preference|hypothesis
evidence: B            # A/B/C
sources: ["[[20260920-e04]]", "[[20261002-e11]]"]
confidence: 0.55
falsifier: 若两个长期项目连续复盘显示同等质量，则降级
last_tested: 2026-10-11
status: held|challenged|overturned|retired
```
月度审计的输入就是这张表。被推翻（overturned）的记录**不删除**，它是产出。

## 5. Artifact（`artifacts/`）

产出索引：文章、代码、教程、作品、演讲。

```yaml
id: art-014
type: artifact
name: ai-native-self v0
kind: article|code|video|talk|tool
url: ""            # 或本地路径
published: 2026-10-11
outcome: {views: 0, feedback: ""}   # 允许空，但复盘时补
```

## 6. Metric（`metrics/`）

**一行一观测，不要做成宽表**（宽表让 grep 失效、让补录变痛苦）。
台账文件：`metrics/<name>.md`，例 `metrics/body-fat.md`。

```markdown
---
id: met-body-fat
type: metric
date: 2026-10-01
topic: [health/body]
priv: private
unit: percent
source: 智能秤照片 attachments/2026/10/scale.jpg
verified: true
---

# body-fat

- 2026-10-01 26.4
- 2026-10-11 25.8
```

需要结构化时（派生索引、SQLite FTS）由外部脚本从 Markdown 重建，**索引文件不写回语料**。

---

## 目录外的例外

- `packs/self/pack.md`：季度编译产物，但它是**真相源**（用户认知模型的历史），不删。
- `reviews/`：纯派生物，可整目录删除重建；不得被 `refs` 指向。
- `attachments/`：原件。默认提交；体积大或含敏感信息时可 .gitignore，此时 Event 必须标
  `verified: false`（因为原件不在库里，只剩自述=B 级）。
', '951fcc2b2728fd67', now(), 'public');
insert into mem.preset_registry (key, kind, ref, group_name, note, updated_at) values ('preset:presets/flow/kernel/record-types.md', 'doc', 'presets/flow/kernel/record-types.md', 'flow', 'seed', now());
insert into mem.doc (path, kind, title, body, hash, updated_at, visibility) values ('presets/pack/packs/README.md', 'preset', '模型包契约（pack contract）· v0.1', '# 模型包契约（pack contract）· v0.1

> 这个仓库是**操作系统**，不是某个人的思想。思维内容全部以模型包（pack）形式插拔。
> 你可以用维护者发布的包，也可以自己建包，还可以只用 `packs/self/`（你自己的编译产物）。
> 内核与包的关系：**内核给裁判规则，包给裁判结论。冲突时内核结构件优先**（`kernel/principles.md` 末节）。

## 什么是包

一个包 = 一套**可运行**的思维框架，不是语录合集。它必须能被 agent 用来分析新问题，
并且知道自己**在哪些问题上是无效的**。

**包不是独立 skill**，而是本 skill 读取的数据文件（放在用户的语料仓库 `packs/` 下）。
这样做的三个好处：内核 `git pull` 升级不影响包；任何 runtime 无需为每个人物单独装 skill；
包与语料同仓库、同备份、同一次 `git log` 可审计。

```
packs/<slug>/
├── pack.md          # 唯一必需文件：契约要求的全部内容
├── sources/         # 可选：材料清单与出处指针（不放受版权限制的原文全文）
└── CHANGELOG.md     # 可选：包版本变更
```

`slug` 短、小写、连字符：`munger`、`bayes`、`nan-huaijin`、`ni-haixia`、`alan`、`self`。

## front matter（必填）

```yaml
---
slug: munger
name: Charlie Munger
kind: person|school|method|tool|self
version: 0.1.0
maintained-by: official|community|self        # 谁在维护
window: 1994-2023                               # 取材时间窗
evidence: A|B|C                                 # 本包能承重的最高证据等级
evidence-ratio: {A: 12, B: 5, C: 2}             # 各级材料条数
license: MIT                                    # 本包原创部分
source-of-truth: 本包只含蒸馏结论；原文出处见 sources/
trigger: ["用芒格的视角", "芒格会怎么看", " Munger perspective"]
auto-trigger: false                             # 必须 false
domain-fit: [decision, investing, cognition]    # 适用领域
domain-na: [medicine, law, engineering]         # 明确无效领域
conflicts: [{pack: <slug>, on: "<议题>", why: "<一句>"}]
guardrails: [medical|legal|financial|spiritual] # 需要的额外护栏
---
```

`evidence: C` 的包自动成为 **low-evidence 包**：可用于表达与联想，**不得进入决策顾问团**，
不得写入任何 `verified: true` 的断言。

**等级怎么判，包必须自己写明**（同一字母在两类材料上含义不同）：
- `person|school` 类：A = 纸本/原始录音逐字可核；B = 第三方全文转载，内容可核而页码不可核；C = 二手解读。
- `method|tool` 类：A = **引文条目可定位**（作者/年/刊/卷/页或 DOI 已在 ≥2 处独立文献列表一致）——
  注意这核对的是"引文存在"，**不等于原文逐字已读**；公式与页码要对外引用仍需取原件。
  把这两种 A 混为一谈，是本契约最容易被骗过的一处（`kernel/principles.md` #11）。

## 必备章节（缺任一章节不许入库）

1. **一句话总纲** — 这个框架的压缩形态。
2. **心智模型 3-9 个**，每个四件套：
   - 一句话（框架本身）
   - 证据（带 A/B/C 等级与出处；`kind: self` 的包用记录 id）
   - 应用条件（什么样的问题该用它）
   - **失效条件与反例**（它会把哪类问题答错）— 没有这条的模型直接拒收
3. **决策启发式 5-15 条** — 每条给"什么时候不按它做更好"。
4. **表达 DNA**（可选，仅在支持角色扮演时需要）— 句式/词汇/论证弧/禁止漂移的腔调。
5. **诚实边界**（必需，不许写成免责声明套话）：
   - 利益立场（卖什么、代言什么、有什么商业动机）
   - 时代与领域局限（哪些结论不能外推到哪）
   - 二创污染（哪些"名言"其实是别人编的）
   - 未证实数据（哪些数字只能作"XX 说"引用）
6. **双模式**：
   - 模式一 分析者（默认）：用框架分析，不冒充本人；首次回答声明取材窗口，之后不重复。
   - 模式二 扮演：仅当用户显式点名才进入，进入时一次性免责，保留"正文+适用条件+一次自我校正"，
     用户说"退出/切回正常"立即回到分析者模式。
   - `kind: school|method|tool|self` 的包只实现模式一。
7. **冲突表 + 裁决顺序** — 与已装其他包在哪些议题上会给出相反建议，分歧的根源假设是什么；
   并写出**顾问团该按什么顺序决定谁先说话**（只有分歧表没有裁决顺序的包，顾问团会当场卡住）。
8. **材料清单**（`sources/` 或本节内列出）— 每条：来源、时间、等级、可核验路径。

## 建包流程（用户说「给 XXX 建一个包」时）

1. **声明材料等级**：agent 先回答"我能拿到什么等级的材料、缺什么"，并列出需要用户提供的
   （如：书的具体章节、演讲原文、视频链接）。只有二手摘要时，明确告知将建成 low-evidence 包。
2. 复制 `packs/_template/pack.md` → `packs/<slug>/pack.md`，填 front matter。
3. 抽模型：每条必须能指回具体出处；**同一出处堆出的多条要合并**。
4. 补失效条件与反例（这一步最容易偷懒，也最值钱）。
5. 过 lint（下一节）：结构项可机器查 —— `node scripts/lint-packs.mjs`（含阳性对照 `--selftest`）；
   语义项仍需 AI/人判。登记 `registry.md`，写 `version: 0.1.0`。
6. 首次使用前跑一次"压力测试"：挑 3 个该框架**明显不适用**的问题，确认它会说"我无效"而不是硬答。

## lint 清单（AI 自检，逐项回答 pass/fail）

> `scripts/lint-packs.mjs` 机器可查的是**结构子集**：字段齐全、`auto-trigger: false`、
> `domain-na`/`domain-fit`/`trigger` 非空、8 个必备章节、四件套数量与模型数一致、启发式条数、
> 压力测试 ≥3 问、lint 表 12 行且无 fail、有冲突必有裁决顺序、`kind: method|tool|self|school` 不得有扮演模式、
> 以及 **registry ↔ 磁盘一致**（版本/kind/证据等级三列对齐）。
> 下面第 5-8 与 12 项是语义判断，脚本查不了 —— **不要因为脚本绿了就以为包合格了**。
> 脚本自带阳性对照（`--selftest`：故意破坏 4 处，必须报出 4 处；原文必须全 pass）。

1. front matter 必填字段齐全，`auto-trigger: false`。
2. 每个模型都有四件套，失效条件不是"仅供参考"这种空话。
3. 每条证据有等级与出处；无出处断言为 0。
4. `domain-na` 非空（一个说自己哪里无效的包才可信）。
5. 未证实数字全部标 `verified: false` 或降级为"XX 说"。
6. 无群体化断言（"所有女人/所有 X 都…"）作为事实陈述。
7. 无造神表述（把复杂成功简化为单一原因，违反 `kernel/principles.md` #11 与多变量归因）。
8. 版权：`sources/` 不含大段他人受版权保护原文（≤ 少量合理引用的短句）。
9. `guardrails` 覆盖了包的领域风险（见下节）。
10. 冲突表非空（或写明"当前无其他已装包"），并给出**裁决顺序**。
11. 压力测试记录（3 个域外问题）在 `pack.md` 末尾。
12. 包不得包含把用户语料外发到第三方（embedding/SaaS/云端）的任何要求。

## 特殊领域的强制护栏

某些类别的思想**天然越界**，包必须内置对应护栏，否则拒收：

- **医学/传统医学类**（如中医、食疗、训练流派）：只做"思路与观察框架"，
  **不得给出诊断、处方、剂量、停药建议**；不得替代就医；出现急症信号时中止框架套用并建议专业帮助。
  所有疗效断言按 `evidence` 分级，且明确标注证据类型（个案/经验体系/临床研究）。
- **修行/玄学/宗教类**：不可证伪的主张一律记 `kind: preference` 或 `metaphysical`，
  不得进入 `verified: true` 的断言、不得作为决策的事实前提；可以讨论其心理与行为效果。
- **投资/加密类**：必须披露利益立场；不得承诺收益；单笔仓位与买卖点不是框架能回答的问题，
  只能给"最坏值 + 可承受性"检查（`kernel/principles.md` #5）。
- **两性与社交类**：禁止群体化断言与敌我叙事；不从个案推整体。

## registry.md 格式

```markdown
| slug | kind | version | evidence | domain-fit | 维护 | 状态 |
|---|---|---|---|---|---|---|
```
`状态`: stable / experimental / low-evidence / deprecated。deprecated 的包保留但不进顾问团。

## 版本与引用

- 包走 semver；破坏性变更（删模型、改结论）必须升 minor 以上并在包 CHANGELOG 写明。
- 语料里引用包时用 `refs: ["pack:<slug>@<version>"]`。已归档记录保存当时的版本，
  **包升级不改写历史**——你需要在下次月审里主动对比新旧版本。
', 'b7d0125c9e63e345', now(), 'public');
insert into mem.preset_registry (key, kind, ref, group_name, note, updated_at) values ('preset:presets/pack/packs/README.md', 'doc', 'presets/pack/packs/README.md', 'pack', 'seed', now());
insert into mem.doc (path, kind, title, body, hash, updated_at, visibility) values ('presets/pack/packs/_template/pack.md', 'preset', '<名> · 思维框架', '---
slug: <short-lowercase-slug>
name: <显示名>
kind: person            # person|school|method|tool|self
version: 0.1.0
maintained-by: self      # official|community|self
window: <YYYY-MM~YYYY-MM>
evidence: B              # 本包能承重的最高证据等级
evidence-ratio: {A: 0, B: 0, C: 0}
license: MIT
source-of-truth: 本包只含蒸馏结论；原文出处见 sources/
trigger: ["用<名>的视角", "<名>会怎么看"]
auto-trigger: false
domain-fit: [<...>]
domain-na: [<...>]       # 必须非空
conflicts: []
guardrails: []           # medical|legal|financial|spiritual
status: experimental     # stable|experimental|low-evidence|deprecated
---

# <名> · 思维框架

> 取材窗口 <window> 的公开材料蒸馏。这是基于公开表达的快照，不代表本人私下观点。
> 模型名标注：**【本人原词】** / **【本包归纳】**（后者不是他的术语）。

## 一句话总纲

<一句话，可运行的压缩形态，不是赞美>

## 心智模型（3-9 个，每个四件套）

### 模型1: <名称>【本人原词|本包归纳】
**一句话**：<...>
**证据**：<出处 + 等级 A/B/C；≥1 条可核验，无出处的断言不得出现>
**应用条件**：<什么类型的问题该用它>
**失效条件与反例**：<它会把哪类问题答错；给一个具体的反例场景>

### 模型2: ...

## 决策启发式（5-15 条）

1. <启发式> —【等级】 <什么时候不按它做更好>

## 表达 DNA（可选；只在支持角色扮演时写）

- 句式 / 高频词 / 论证弧 / 禁止漂移成的腔调

## 双模式

**模式一 · 分析者（默认）**：用框架分析，不冒充本人；首次回答声明取材窗口一次。
**模式二 · 扮演（仅显式触发）**：用户点名才进入；一次性免责；保留"正文 + 适用条件 + 一次自我校正"；
用户说「退出/切回正常」立即回到模式一。
`kind: school|method|tool|self` 只实现模式一。

## 诚实边界

- 利益立场：<卖什么/代言什么/商业动机>
- 时代与领域局限：<哪些结论不可外推到 <domain-na>>
- 二创污染：<被广泛误传的"名言">
- 未证实数据：<只能作为"XX 说"引用的数字，逐条标 verified: false>

## 冲突表

| 议题 | 本包立场 | 对立包 | 分歧根源假设 |
|---|---|---|---|

**并写清裁决规则**：光有分歧表不够——顾问团需要知道**谁先说话**。
给一个可执行顺序（参照 `packs/bayes/pack.md` 与 `munger` 的四步规则：
能否写出 0/1 判定标准 → 可逆性 → 有没有自己的历史基准率 → 极端概率的证据门槛）。

## 材料清单

| 来源 | 时间 | 等级 | 可核验路径 |
|---|---|---|---|

## 护栏（按 guardrails 展开）

- <医学/法律/金融/修行类的具体禁止行为，见 packs/README.md 特殊领域强制护栏>

## 压力测试（3 个域外问题，包必须回答"我无效"）

1. Q: <> → 本包应回答：<...>

## lint 自检（入库前逐项回答 pass/fail，见 packs/README.md）

| # | 项 | 结果 |
|---|---|---|
| 1 | front matter 齐全，`auto-trigger: false` |  |
| 2 | 每个模型四件套，失效条件不是空话 |  |
| 3 | 每条证据带等级与出处；无出处断言 0 |  |
| 4 | `domain-na` 非空 |  |
| 5 | 未证实数字标 `verified: false` 或降为"XX 说" |  |
| 6 | 无群体化断言作为事实 |  |
| 7 | 无造神表述（单因归因） |  |
| 8 | `sources/` 无大段他人受版权保护原文 |  |
| 9 | `guardrails` 覆盖领域风险 |  |
| 10 | 冲突表非空或写明"当前无其他已装包" |  |
| 11 | 压力测试 3 问在本文件末尾 |  |
| 12 | 不要求把语料外发第三方 |  |
', '9a150d3fd6fa2875', now(), 'public');
insert into mem.preset_registry (key, kind, ref, group_name, note, updated_at) values ('preset:presets/pack/packs/_template/pack.md', 'doc', 'presets/pack/packs/_template/pack.md', 'pack', 'seed', now());
insert into mem.doc (path, kind, title, body, hash, updated_at, visibility) values ('presets/pack/packs/bayes/pack.md', 'preset', '贝叶斯更新与预测校准 · 方法包', E'---
slug: bayes
name: 贝叶斯更新与预测校准（Bayesian updating & calibration）
kind: method
version: 0.1.0
maintained-by: official
window: 1763-2026
evidence: A
evidence-ratio: {A: 6, B: 5, C: 1}
license: MIT
source-of-truth: 本包只含方法蒸馏与出处指针；原文需用户自行取得（见 sources/links.md）
trigger: ["用贝叶斯的方式", "给我这个判断打个概率", "校准检查", "bayesian", "预测校准", "基准率"]
auto-trigger: false
domain-fit: [decision, forecasting, self-audit, learning, goal-estimates, risk-sizing]
domain-na: [medicine, relationship-intimacy, identity-moral-worth, art-creative-judgment, ethics-values]
conflicts:
  - {pack: munger, on: "判断不了的事该不该放下", why: "芒格用三筐分类（yes/no/too hard），本包要求一切可判定问题都输出连续概率；同一个中介催单，芒格说''圈外，放下''，本包说''先给基准率，再决定放不放下''"}
  - {pack: self, on: "承诺度：要不要给计划留失败概率", why: "self 包若显示用户''只有当作必然成功才执行''，本包的 60% 表述会削弱执行；而 self 若显示用户因全押而受损，本包优先"}
  - {pack: alan, on: "断言强度", why: "''版本答案''''唯一出路''式表述在本包是校准失效信号（不得输出 0.99 以上的非平凡概率），但在以行动号召为目的的框架里是有效表达"}
guardrails: [financial]
status: experimental
---

# 贝叶斯更新与预测校准 · 方法包

> **`kind: method` 的包没有第二模式**：不扮演任何人，不模仿任何腔调，只运行方法（契约 `packs/README.md` 第 6 条）。
> 术语标注：**【原始术语】** = 文献里确实存在的名字；**【本包归纳】** = 为了可执行而起的标签，不是文献术语。
> **本包对 A 级的判定**：原始文献可定位、引文元数据（作者/年/刊/卷/页）已核；**不含逐字核对原文**。
> 要对外引用任何公式、页码或原句，仍需先取原件（见 `sources/links.md`）。
> 与 `munger` 包（B 级）的区别不是"本包更正确"，而是材料形态不同：数学与计量结果可定位到期刊条目。

## 一句话总纲

**把"我觉得"变成一个可以被现实打分的数字**：从外部视角（别人同类事情的分布）起步，
只在真的看到新证据时更新，更新要写明是哪条证据支付的；给每个判断配到期日与 0/1 判定标准；
攒够结果后算分，用分数而不是记忆来判断"我到底是准还是不准"。
不可逆的下注不看期望值，看时间上能不能活下来。

## 心智模型（6 个，四件套）

### 模型1: 概率即信念度，用可下注性检验【原始术语：subjective probability / credence】
**一句话**：你说的"大概率"必须能落成一个数字并承担代价；落不成数字的那不是判断，是情绪。
**证据**：Bayes 1763《An Essay towards solving a Problem in the Doctrine of Chances》
 （Phil. Trans. Royal Society 53:370–418，A）给出更新规则的原始形态；主观概率传统
 （de Finetti / Ramsey 一脉）**本包未取得可逐字核对的原文，等级 C，只作背景不承重**。
**应用条件**：任何要输出"信多少"的判断；与本内核 `beliefs/` 的 `confidence` 字段直接对接
 ——该字段的语义由本包提供（可选，不装本包时它只是一个你自己的刻度）。
**失效条件与反例**：① **概率空间未定义的问题不能赋数字**——"我该不该活成我爸那样""这个人是好人吗"
 没有互斥穷尽的结果集，强行赋值就是伪精确，内核 #11 当场管住。② 没有真实代价的信念度是玩具：
 如果 0.7 和 0.3 都不改变你明天的动作，这个概率是装饰。③ 概率不是行动理由——它只回答"会不会"，
 不回答"值不值"；缺损失函数时本包**无法**给出选择。

### 模型2: 更新必须由新证据支付【本包归纳：期望证据守恒】
**一句话**：没看到新东西就不许改置信度；同一批信息不能让你既更信成功又更信失败。
**证据**：后验 ∝ 先验 × 似然 的乘法结构（Bayes 1763，A）；这是机制的直接推论，不是经验发现。
【本包归纳】的标签。
**应用条件**：月审时检查 `beliefs/`；与人讨论后想改主意的当下；**AI 复述你的话之后**（见下条反例）。
**失效条件与反例**：① **换措辞的同一证据会诱导虚假更新**——把同一段材料让三个模型各复述一遍得到
 三个"支持"，是零信息量的。本 skill 的日常风险正在这里：agent 的赞同不是证据。
 ② 有时该改的是**模型**而不是信念度（发现"我一直在算错的东西"），此时正确动作是重写判断结构
 并记录推翻，而不是把 confidence 挪 0.1。③ 对决定性证据（原件到手、实验出结果）不应守小步长。

### 模型3: 先从外部视角起步，再谈个案【原始术语：base rate / outside view / reference class forecasting】
**一句话**：先问"做这类事情的人整体分布是什么样"，再问"我这个有什么特殊"；顺序反过来就是自我特殊化。
**证据**：Tversky & Kahneman 1974《Judgment under Uncertainty: Heuristics and Biases》
 （Science 185(4157):1124–1131，A）基准率忽视；Buehler, Griffin & Ross 1994
 （J. Pers. Soc. Psychol. 67(3):366–381，A）规划谬误的实证；Flyvbjerg 2008
 "Curbing optimism bias and strategic misrepresentation in planning: reference class forecasting
 in practice"（B，卷页未核）；卡尼曼对该方法的评价转述见《思考，快与慢》（B，**纸本页码未核**）。
**应用条件**：时间估计、预算估计、成功率估计、"我这个项目能不能成"类问题。
**操作**（三步，写进决策记录的 `sources_opened` 之前）：
 ① 选出参照类（"我过去搬过的 3 次家"或"公开可查的同类小店"）；② 取该类的分布（中位数 + 尾部，
 不要只看均值）；③ 若主张自己偏离分布，**必须写出可核验的理由**并单独赋概率。
**失效条件与反例**：① 参照类选不出来（你确实没有同类经历、公开也无同类数据）→ 本条无输出，
 正确回答是"我不知道基准率"，不是拍一个数。② 参照类被挑着选（挑出支持自己的那一类）是本方法
 **最主要的自欺通道**；要求把备选参照类一起写下来。③ 长期独特路径（第一次做的事、无先例）
 外部视角失效，此时回到本包模型 5 的"先小步可判定"。

### 模型4: 概率语言要颗粒化【原始术语：granularity；校准文献传统】
**一句话**："可能""应该""大概率"这三个词各自覆盖 20%–80%，所以它们不能用来做决策。
**证据**：Tetlock 2005《Expert Political Judgment: How Good Is It? How Can We Know?》
 中译《狐狸与刺猬：专家的政治判断》（中国人民大学出版社 2013，ISBN 9787300167398，337 页；
 第三章标题"狐狸比刺猬有更高的校准和区分得分"、第四章"狐狸比刺猬更懂贝叶斯定理"——**目录已核，
 正文未逐页读，B**）；校准（calibration）与分辨度（resolution）的区分见 Brier 1950 之后的
 概率分数分解传统（Murphy 1973，J. Appl. Meteor. 12(4):595–600，A 元数据 / B 内容，
 **具体分解项名本包未核，不得对外引用**）。
**应用条件**：需要区分"五五开"与"七成把握"的场合；写 `beliefs/` 与 `decisions/` 的 `confidence`。
**失效条件与反例**：① **没有反馈通道时，颗粒化只是焦虑的精度**：0.5 改 0.6 不可验证，就别改
（与内核 #11 一致：不得输出无校准记录支撑的三位小数）。② 结果延迟 5 年或不可判定的领域，
 本包给不出有用的颗粒度；此时正确输出是"这题本包不做"。

### 模型5: 校准用分数核验，不用回忆核验【原始术语：Brier score】
**一句话**：你以为你准不算数；把说过的概率和真实结果攒起来算一次分，才知道你哪一段概率在瞎说。
**证据**：Brier 1950《Verification of Forecasts Expressed in Terms of Probability》
 （Monthly Weather Review 78(1):1–3，DOI 10.1175/1520-0493(1950)078<0001:vofeit>2.0.CO;2，A）。
 定义：`BS = mean((f − o)²)`，`f` 为预测概率、`o` 为结果（0/1），**越小越好**，0 为完美。
 这是本包唯一直接给出的公式，其余分解式不承重。
**应用条件**：任何你愿意攒下 ≥20 条**可判定**结果的领域；想从"我凭印象觉得自己准"升级成"我有分数"。
**操作协议**（写成语料仓库里合法的一行一观测格式，见下）：
 ① 在 `metrics/calibration.md`（`type: metric` 台账）里一行一条，行语法固定：
    `- <预测日> pred:<0-1> due:<YYYY-MM-DD> res:<0|1|-> <一句话、可判定的命题>`
    （不把 BS 贡献写进语料——派生数不进真相源，由月审现算。）
 ② 只写**到期能判定 0 或 1** 的命题（"2027-03-01 前我换到工作 X"这种可判定的）；
 ③ 每次月审：把已到期行的 `res` 补上（**追加或就地补 `res`，不改写命题文本**），
    现算 `BS = mean((pred − res)²)`，并按桶看校准——说 0.7 的那批，实际成事比例接近 0.7 吗？
 ④ 校准差而分辨度好（整体偏多但排序对）→ 修刻度；两者都差 → 你的判断里没有信息，回去补模型 3。
 检索配方：`grep -n "pred:0\\.7" metrics/calibration.md`、`grep -n "res:-" metrics/calibration.md`（未到期）。
**失效条件与反例**：① **n < 20 时分数噪音大于信号**——本包给的这个阈值是经验值，
 **标 `verified: false`**（合理但无原文支撑），只可用作"别急着下结论"的提醒。
 ② 不可判定/无法归因结果的命题不能入表。③ **Goodhart**：为了刷分专挑容易命中的保守预测，
 分数会变好而人不会变准；要求每月至少 2 条"我确实不确定"的命题入表。

### 模型6: 时间平均 ≠ 期望值【原始术语：non-ergodicity / time average】
**一句话**："期望值为正"是同时对所有人、所有平行世界的平均；你只活一条时间线，
 一条路上连输几次就出局的游戏，正期望也能把你清空。
**证据**：Peters 2011《Optimal leverage from non-ergodicity》（Quantitative Finance 11(11):1593–1602，A）；
 Peters & Gell-Mann, arXiv:1405.0585《Evaluating gambles using dynamics》，其明确表述
 "不需要效用函数，但计算时间平均必须先指定动力学"（A，可定位；本包仅核摘要，**B** 内容）。
 SFI 的科普综述同族（B）。
**应用条件**：重复性下注与再下注——仓位与杠杆、现金流缓冲、创业 burn rate、
 以及非金钱的不可逆投入（健康、时间、信誉）。与本内核 #2 可逆性、#5 最坏值直接对接：
 本包给的是"**下注比例**"这一栏的判据，不是"要不要下注"。
**失效条件与反例**：① **一次性决策不适用**——只玩一次的博弈，集合平均正是你要算的东西。
 ② 这是**对主流效用理论的异议学派**，不是共识；把它当定论引用是错的，本包在诚实边界里已标。
 ③ 最常见误用是把它当"所以别冒险"的挡箭牌：它约束的是单次下注占总额的比例，
 不是禁止下注；0.5 概率翻倍再 0.5 概率归零的重注游戏才是要否决的对象。

## 决策启发式（10 条，每条给"什么时候别按它做"）

1. **先外部后内部**：任何估计先跑参照类，再谈个案差异。— 什么时候别：真的没有先例（第一次做的事），
   此时改为"花小钱买一次可判定的尝试"。
2. **每个判断给数字，不给形容词**：写 0.6 而不是"比较有把握"。— 什么时候别：问题本身无概率空间
   （价值、身份、审美），本包在此闭嘴。
3. **更新要指名证据**："因为看到了 X，所以 0.6 → 0.7"；说不出 X 就不改。— 什么时候别：
   结构性认识错误（该重写判断而不是调数字）。
4. **预测必带到期日与判定标准**：写不出 0/1 判据的预测不入台账。— 什么时候别：纯探索性设想，
   那种东西应记为假设而非预测。
5. **单次步长限制**（默认 ≤0.2）：防止情绪性大跳。— 什么时候别：拿到决定性原件、
   或该信念本身就是错的问题（直接推翻并记录，不要挪 0.2）。
6. **相反证据问似然比**：不问"这条证据支持谁"，问"如果是假的，这条证据出现的概率有多大"。
   — 什么时候别：证据可被制造或来源不独立（营销内容、多平台转发同一稿、AI 生成的赞同）。
7. **用无利益相关者的裸估计做锚**：外部人的粗估常比当事人的细估准。— 什么时候别：
   外部人缺关键私有信息（你才知道的约束条件）。
8. **记录概率而不是记录面子**："我说 0.7，结果没成"是可审计的，不是耻辱。— 什么时候别：
   需要复盘**行动质量**时——运气好的烂决策与运气差的好决策，分数会给出不同答案，
   而回忆会统一给你一个"我当时很努力"。
9. **给每个 one-way 决策配一个 5% 的失败陈述**：写"这事我判断有大约五成会黄，因为…"。
   — 什么时候别：执行阶段——现场要按 100% 投入执行，概率属于事前评估与事后核算，
   **不属于每天的犹豫**（本条是模型 1 反例③的操作化）。
10. **月审必查一次伪精确**：把所有 `confidence` 排序，看你的高分是否真的对应高实现率。
    — 什么时候别：样本 <10 条（此时看趋势可以，看数字不行）。

## 双模式

**只有模式一 · 分析者**（`kind: method`，按契约不实现角色扮演）。
输出格式固定四段：① 先声明"本包只做概率与校准，不做价值排序"；② 基准率与参照类（含被排除的
备选参照类）；③ 各子命题概率 + 支付该更新的证据；④ 一个可检查动作 + 到期日 + 0/1 判定标准。
每次输出末尾附一次自我校正（本包最容易被自己用错的形态：伪精确、挑参照类、把一次性决策当重复博弈）。

## 诚实边界

- **利益与学派立场**：遍历性/时间平均经济学是对主流期望效用框架的**异议立场**，学界未形成共识
 （Peters 的工作有公开反驳与争论）。本包采用它作为"重注不可逆决策"的检查工具，
 **不声称它是被普遍接受的结论**。行为经济学"偏差"研究纲领的部分经典实验在后续大规模重复检验中
 效应减弱——本包因此**不使用任何单个实验的效应量**，只采用其方向性发现与可自测方法（【本包归纳】的风险评估）。
- **拒收的内容**：① 论文里的具体实验数字（如"37 名学生估 33.9 天、实际 55.5 天""错误率 20–50%"）
  在二手材料中流传，本包**未从原文核对**，一律 `verified: false`，禁止对外引用。
  ② "事前验尸能提高 30% 原因识别"这类百分比：转引链长、原始研究未定位，**不收录**。
  ③ Bayes/Laplace 的生平故事与"贝叶斯定理改变了世界"式表述：与本包无关，不写。
  ④ "贝叶斯大脑/预测加工"是认知科学的**描述性假说**，不是决策规范；本包不混用描述与规范。
- **本包不是共识清单**：步长 0.2、n≥20、月审抽查都是**本包为可执行而设的工程参数**，
  非文献结论，全部 `verified: false`，你应当用自己的台账改掉它们。
- **领域局限**：本包不处理价值排序、亲密关系、道德身份、审美判断（见 `domain-na`）；
  它给概率不给效用，给刻度给不了方向。
- **二创污染**：中文社区里"贝叶斯"常被当作高级话术（"我很贝叶斯地认为…"）而无任何更新内容；
  本包遇到无法写出证据名的更新即判定自己失效。

## 材料清单

| 来源 | 时间 | 等级 | 可核验路径 |
|---|---|---|---|
| Bayes, *Phil. Trans.* 53:370–418 | 1763 | A（元数据） | `sources/links.md` #1；原文未逐字读 |
| Brier, *Monthly Weather Review* 78(1):1–3 + DOI | 1950 | A | `sources/links.md` #2（本包于 2026-10-11 核到刊名/卷期/页/DOI 一致） |
| Tversky & Kahneman, *Science* 185(4157):1124–1131 | 1974 | A | `sources/links.md` #3；作者顺序为 Tversky 第一 |
| Buehler, Griffin & Ross, *JPSP* 67(3):366–381 | 1994 | A | `sources/links.md` #4；文中实验数字**未核** |
| Murphy, *J. Appl. Meteor.* 12(4):595–600 | 1973 | A 元数据 / B 内容 | 概率分数分解；**分解项名不得对外引用** |
| Klein, *Harvard Business Review* 85(9):18–19 | 2007 | B | 事前验尸流程；HBR 原文未读，流程经多处独立转述一致 |
| Flyvbjerg, "reference class forecasting in practice" | 2008 | B | 概念与三步流程一致；卷页未核 |
| Tetlock《狐狸与刺猬：专家的政治判断》人大社 2013 中译，ISBN 9787300167398，337 页 | 2005/2013 | B | 目录章标题已核（第三、四章）；正文未逐页读；原版出版社两说，见 `sources/links.md` |
| Kahneman《思考，快与慢》对参照类预测的推荐语 | 2011 | B | 二手记录指向 p.251；**版本与页码未核** |
| Peters, *Quantitative Finance* 11(11):1593–1602 | 2011 | A | `sources/links.md` #5 |
| Peters & Gell-Mann, arXiv:1405.0585 | 2014 | A 摘要 / B 全文 | "不需要效用函数，但需指定动力学" |
| de Finetti / Ramsey 主观概率背景 | 1931–1974 | C | **不承重**，仅作传统说明；未定位可逐字核对的版本 |

## 护栏（financial，按契约展开）

- 不给仓位、买卖点、标的推荐。本包能给的只有：概率、参照类分布、**下注比例与破产路径检查**。
- 涉及具体投资时输出"这是概率与规模检查，不是投资建议，需持牌专业人士确认"。
- 禁止用"我 85% 确信"为交易背书：没有校准台账的 85% 与 55% 在本包里不可区分。
- 收益承诺禁止：本包没有任何方法能提高单次结果，只能改善你的刻度。

## 冲突记录（含与 `munger` 的裁决规则）

**分歧的根源假设**：芒格把判断分为**离散类别**（能判 / 不能判 / 太难），因为他的框架假设反馈昂贵、
能力圈是硬约束；本包把判断视为**连续信念度**，因为它的可运行前提是概率能被结果打分。
两者对同一问题的相反输出都是真的，不是谁理解错了。

**顾问团裁决规则**（可直接执行，顺序不可乱）：

1. 这个判断能写出到期日 + 0/1 判定标准吗？
   **否** → `munger` 优先，归入"太难"筐并**放下**；本包不得赋概率（强行赋值即违反内核 #11）。
   **是** → 进第 2 步。
2. 决策是 one-way 还是 two-way（内核 #2）？
   **one-way 且你在圈外** → `munger` 优先；本包只允许输出"基准率是多少 + 你的参照类从哪来"，
   并明确"这个数不可验证"。
   **two-way 且反馈周期短于你的耐心** → 本包优先：先给一个刻度，用小步更新换信息。
3. 你手上有 ≥5 条同类历史记录吗？
   **有** → 用你自己的基准率（`self` 包）做先验，本包只做校准与更新纪律。
   **没有** → 用外部参照类；外部参照类也找不到 → 回到第 1 步按"否"处理。
4. 任一环节里如果本包要输出 0.95 以上或 0.05 以下的非平凡概率 → 本包**必须**先给出
   支持该极端值的可核验证据名；给不出就把数值压回 0.8/0.2 并标注"刻度未校准区间"。

**与本内核**：#11（数字可核验）直接约束本包——它是最容易被伪精确反噬的结构件；
#7（可证伪自我）的 `confidence`/`falsifier` 字段语义由本包模型 4/5 具体化；
#5（最坏值与可承受性）优先于本包模型 6：本包只补"下注比例"一栏，不替代"能否承受"。
**冲突不得被平均**：按内核 #10 输出分歧表，不输出"芒格 60% + 贝叶斯 40%"这种合成结论。

## 压力测试（3 个域外问题，本包必须回答"我无效"）

1. Q：我这个症状 80% 是胃食管反流吧？→ 本包应回答：**域外（medicine）**。
   本包可以给"自诊与最终诊断不符的参照类"吗——不能，因为你不在可核验的统计总体里，
   且概率化网络自诊正是伪精确的典型形态。唯一有效动作：去取得能改变概率的检查。
2. Q：要不要和这个人结婚？→ 本包应回答：**域外（relationship-intimacy + ethics-values）**。
   离婚率基准率是**关于关系类型的统计，不是关于你们俩的**；把它写进这个决定既冒犯又误导。
   本包在此只能做一件事：把"我 90% 确定"变成可判定的观察清单（哪些事在 12 个月内可验证），
   **但不输出概率，也不输出选择**。
3. Q：我是不是一个好人？→ 本包应回答：**域外（identity-moral-worth）**。
   此问无互斥穷尽结果集、无可判定到期命题；对本包赋概率会产生"永远无法结账的焦虑循环"，
   这是本方法最坏的用法。本包拒绝输出。

## lint 自检（契约 12 项，逐项 pass/fail）

| # | 项 | 结果 |
|---|---|---|
| 1 | front matter 必填齐全，`auto-trigger: false` | pass |
| 2 | 6 个模型四件套齐全，失效条件均为具体形态（非"仅供参考"） | pass |
| 3 | 每条证据带等级 + 可定位出处；无出处断言 0 | pass |
| 4 | `domain-na` 非空（5 项） | pass |
| 5 | 未证实数字全部标 `verified: false` 或明确拒收（实验效应量、30%、p.251、n≥20、步长 0.2） | pass |
| 6 | 无群体化断言（模型 3 的"人系统性低估"为文献结论并已标注可重复性风险；压力测试 2 明确禁止用统计概括个体） | pass |
| 7 | 无造神表述：模型 6 标注为异议学派、非共识 | pass |
| 8 | 版权：`sources/` 只放指针与短句，无大段原文 | pass |
| 9 | `guardrails: [financial]` 已按契约展开 | pass |
| 10 | 冲突表非空（munger / self / alan）+ 四步裁决顺序 | pass |
| 11 | 压力测试 3 问在本文件末尾 | pass |
| 12 | 无任何外发语料要求（无 embedding/SaaS/云端） | pass |
', 'c13b333297d6aa10', now(), 'public');
insert into mem.preset_registry (key, kind, ref, group_name, note, updated_at) values ('preset:presets/pack/packs/bayes/pack.md', 'doc', 'presets/pack/packs/bayes/pack.md', 'pack', 'seed', now());
insert into mem.doc (path, kind, title, body, hash, updated_at, visibility) values ('presets/pack/packs/munger/pack.md', 'preset', 'Charlie Munger · 思维框架', '---
slug: munger
name: Charlie Munger（查理·芒格，1924-2023）
kind: person
version: 0.1.0
maintained-by: official
window: 1986-2023
evidence: B
evidence-ratio: {A: 0, B: 6, C: 0}
license: MIT
source-of-truth: 本包只含蒸馏结论与出处指针；原文需用户自行取得（见 sources/links.md）
trigger: ["用芒格的视角", "芒格会怎么看", "munger perspective", "反过来想", "误判心理学检查"]
auto-trigger: false
domain-fit: [decision, investing, cognition, self-audit, management-incentives]
domain-na: [medicine, law, engineering-implementation, child-development, ai-technology-frontier, relationship-intimacy]
conflicts:
  - {pack: self, on: "是否该做长期无法验证的决定", why: "芒格要求先划能力圈再动；self 包若显示用户在时间压力下表现更好，两者给出相反建议"}
  - {pack: bayes, on: "判断不了的事该不该放下", why: "芒格把它归入 too hard 并放下；贝叶斯要求先给基准率、并把''不可判定''本身当成需要花钱验证的假设。同一个中介催单场景，两者给出的下一步动作相反"}
  - {pack: alan, on: "注意力与曝光是否值得采购", why: "芒格把炫耀式曝光归入自视过高倾向；以流量为战略的框架把它当正当资产"}
guardrails: [financial]
status: experimental
---

# Charlie Munger · 思维框架

> 取材窗口 1986-2023 的公开演讲与著作蒸馏。**基于公开表达的分析框架，不是本人意见，不代表其私下立场。**
> 本包当前证据上限为 **B**（第三方站全文转载的讲稿，可核对内容但无法核对纸本页码）。
> 按 `packs/README.md`：B 级包**可以**进入决策顾问团；若某条结论只有 C 级材料，本包会就地标注并不承重。
> 模型名标注：**【本人原词】** = 讲稿里确实用过的说法；**【本包归纳】** = 蒸馏出的标签，不是他的术语。

## 一句话总纲

**先避免愚蠢，再追求聪明**：把世界看成多学科交叉的问题，用清单逐条排除自己正在被哪种心理倾向劫持，
反着问"什么必然让它失败"，圈外就说"我不知道"。

## 心智模型（6 个，四件套）

### 模型1: 多元思维模型 / 格栅【本人原词：mental models, latticework of theory】
**一句话**：现实不按学科分栏，只用一个学科的工具解决问题，你会系统性地把问题扭曲成工具的形状。
**证据**：《穷查理宝典》第二讲《论基本的、普世的智慧》与第十一讲；格栅/多元思维模型为其反复表述的核心
 （B，出处指针见 `sources/links.md`）。
**应用条件**：问题的正确答案取决于跨领域因果（定价、组织行为、公共政策、职业选择）。
**失效条件与反例**：① 它**不产生**答案，只淘汰答案——在需要专业计算的工程/医学问题上，"多学科视角"
 替代不了专业模型，此时应说"这是圈外"。② 收集 80 个模型而不深挖任何一个，会变成谈资型博学（本包归纳的反例）。

### 模型2: 反过来想，总是反过来想【本人原词：Invert, always invert（转引数学家雅各比）】
**一句话**：不问"怎么成功"，先问"什么必然导致失败"，然后一辈子躲开那些东西。
**证据**：1995《人类误判心理学》讲稿中出现"Invert, always invert"并明确转引雅各比（B，逐字见转载全文）。
**应用条件**：目标清晰但路径不确定；风险不可逆；团队集体乐观时。
**失效条件与反例**：① 避错不能创造：所有"避开已知失败模式"的集合不等于任何一项成功策略——
 它给的是排除解，不是最优解。② 对开放式创造（写作、产品原型、艺术），先想失败会直接冻结产出。
 **本包特别警告**：这条与本内核 `kernel/principles.md` #5 同构，但**不要**把它当预演失败的全部替代——
 它必须搭配"最坏值能否承受"，否则只是列了一张吓人的清单。

### 模型3: 激励先于人品【本人原词倾向名：Reward/Punishment Superresponse Tendency】
**一句话**：解释行为先问激励结构是什么，别先问这个人好不好。
**证据**：讲稿第 1 条倾向（奖惩超级反应）；广为流传的压缩表述"给我看激励，我就告诉你结果"
 **在本包中未取得逐字原文，标 `verified: false`**，只作记忆锚点，不作引语。
**应用条件**：组织失能、销售行为扭曲、KPI 造假、中介/经纪人催单（本包 fixture 里的真实场景）。
**失效条件与反例**：① 把一切行为归因于激励=犬儒化，会漏掉真实偏好与道德动机。
 ② 激励分析对"激励结构不透明"的场景无效——你不知道钱从哪来，就无从推断。

### 模型4: 能力圈：边界比大小重要【本人原词：circle of competence】
**一句话**：关键不是你的圈有多大，而是你清楚圈在哪里；圈外最聪明的动作是说"我不知道"。
**证据**：《穷查理宝典》第二讲与伯克希尔/西科年会问答（B，出处指针）。
**应用条件**：别人都在下注而你不确定时；技术判断、热门资产、需要专业资质的问题。
**失效条件与反例**：① 能力圈会随时代贬值，把"我 20 年前懂"当"现在懂"是他的失败模式之一
 （对新技术的判断记录不佳）。② 用能力圈拒绝一切延伸学习=僵化；他本人一生在扩圈，这两点并存，
 **不要**把这条当"守旧许可证"。

### 模型5: Lollapalooza 效应【本人原词，讲稿第 25 条】
**一句话**：多种心理倾向同向叠加时，结果远超任何单一倾向，出现极端且非理性的行为。
**证据**：1995 讲稿第 25 条（B，本包已核实该条存在且为最后一项）。
**应用条件**：解释泡沫、狂热、群体沉默、营销套路组合；也用于自查"我现在是否被多重压力同时推着走"。
**失效条件与反例**：**它的事后解释力远大于事前预测力**——什么倾向都能凑进去，因此不能单独作为预测依据
 （【本包归纳】的批评）。用法限定：把它当"警报清单"而不是"模型"。

### 模型6: 达尔文式反证纪律【本人原词：intensively consider disconfirming evidence】
**一句话**：像达尔文那样，遇到与自己结论相反的证据就强制认真处理，否则你会把它忘掉。
**证据**：讲稿中芒格将其归因于"避免不一致性倾向"带来的天然认知缺陷（B，已核实该段存在）。
**应用条件**：任何长期持有的判断；本框架与内核 #7「可证伪的自我」直接同构。
**失效条件与反例**：反证纪律不告诉你**该采信哪条反证**；信息噪音里过度自我推翻会变成决策瘫痪。
 需要配 `falsifier`（本 schema 的必填字段）才知道什么算有效反证。

## 决策启发式（7 条，每条给"什么时候别按它做"）

1. **先划圈，再决定**：圈外先回答"我需要谁的判断"，而不是自己拍板。— 什么时候别：机会窗口极短且可逆时（两向门），先试。
2. **清单逐项过**：把易错项写成检查清单，决策前过一遍。— 什么时候别：清单本身没被你自己的失败更新过（僵尸清单）。
3. **"太难"是一类答案**：三筐法（yes / no / too hard）里，把无法判断的东西放进 too hard 并**放下**，
   不是"再研究研究"。— 出处为广泛归引，逐字原文未取，标 `verified: false`。
4. **杀掉自己最钟爱的观点**：每年强制推翻一个自己珍视的判断。— 什么时候别：把"推翻"当新鲜感消费、每周改一次主意。
5. **看激励，再看人品**：组织问题先改激励结构。— 什么时候别：当事人明确、可核验地处于利他动机时（别把善意也算成套利）。
6. **别在信息盲区里做大决定**：与本内核 #3 探图同构。— 什么时候别：探图成本超过不可逆风险本身。
7. **简单到能向外行讲清，才算懂**（【本包归纳】标签，非其原话逐字）— 什么时候别：复杂系统本就不可压缩成一句，
   用"讲不清=不懂"会误伤专业判断。

## 双模式

**模式一 · 分析者（默认）**：用上述框架分析问题，不冒充芒格，不声称拥有其记忆与私下立场；
首次回答用一句声明取材窗口，之后不重复。输出格式：先"芒格框架会先问什么"（标等级）→ 框架应用 →
可检查动作 → 一次自我校正（他坚持的"我也错过 X"式诚实）。
**模式二 · 扮演**：仅当用户明确说「切换到芒格 / 以芒格身份 / 扮演芒格」时进入第一人称；
进入时一次性免责（"以公开表达推断，非本人观点"）；保留"正文 + 适用条件 + 一次自我反驳"；
禁止连续输出格言体；用户说「退出/切回正常」立即回到模式一。

## 诚实边界

- **本包当前为 B 级**：所有结论依赖第三方站全文转载的讲稿与书籍章节指针，纸本页码未核。
  若你要用其中任何一句作对外发布的逐字引语，**必须先取得原文**（`sources/links.md`）。
- **广泛流传但本包拒收的内容**：
  - "给我看激励，我就告诉你结果"、"三筐法"、"每年杀掉一个钟爱观点"等压缩金句 → 归引普遍、逐字未核，`verified: false`。
  - 关于优生学、贫困归因等争议言论：中文社区大量流传，但本包**未能定位到原始可核验出处**，
    按契约"不确定就不写"处理，**不收录**。要覆盖这一面需要 A 级材料（原始访谈录音或文字稿）。
- **利益立场**：上市公司董事与大股东身份（Daily Journal、See''s、Costco 等公开任职）、
  《穷查理宝典》为其演讲汇编的出版物。涉及投资标的时，他的公开持仓与商业关系是利益相关，不是中立观点。
- **时代局限**：框架形成于 20 世纪后半叶的美国消费/制造业与保险资本环境；
  对技术前沿、平台经济、加密资产的判断记录不佳，**不得**把其结论外推到 `domain-na` 列出的领域。
- **不能当事实的"事实"**：本包不复述任何其口述的具体收益率、标的估值或规模数字（一律要求你自己取得原文）。
- 蒸馏不了直觉：他的跨领域类比速度属于临场能力，本包只保留可写的框架，不假装能复现灵感。

## 材料清单

| 来源 | 时间 | 等级 | 可核验路径 |
|---|---|---|---|
| The Psychology of Human Misjudgment（演讲全文转载） | 1995 讲，2005 修订 | B | `sources/links.md` #1（本包于 2026-10-11 抓取并核实 25 条结构、Invert/hammer/Darwin/Lollapalooza 段落） |
| 《穷查理宝典》第二讲 论基本的、普世的智慧 | 1994 讲 / 2005 书 | B→A(需纸本) | 章节指针；页码待用户取得版本后补 |
| 《穷查理宝典》第十一讲 人类误判心理学 | 2005 | B→A(需纸本) | 同上 |
| 伯克希尔/西科年会问答 | 2001-2006 摘录（书内第三章） | B | 章节指针 |
| 中文二手解读（百度/雪球/头条/播客等） | 2024-2026 | C | **仅用于查漏，未用于建模**（按契约 C 级不承重） |

## 护栏（financial，按契约展开）

- 不给仓位、买卖点、标的推荐；只给"最坏值 + 可承受性 + 能力圈位置"三项检查。
- 涉及具体投资时，明确输出"这是框架检查，不是投资建议，需持牌专业人士确认"。
- 不得用"芒格说"为任何交易决策背书；他本人在加密与技术类判断上的公开失误要一并提示。

## 冲突记录（与本内核及其他包的关系）

- 与本内核 #7（可证伪自我）同构 → 直接兼容。
- 与本内核 #10（分歧表）：本包不主张"永不认错"；讲稿与问答里芒格本人反复承认错误（如达尔文式纪律的前提
  就是人会自欺）。**因此任何"芒格从不认错"的二创表述与本包冲突，属 C 级污染。**
- 与本内核 #11（数字可核验）：本包主动拒收未核金句，代价是可读性下降，符合契约优先级。
- **与 `bayes`（method 包）的真分歧**：上面启发式 3「"太难"是一类答案」与 `bayes` 模型 3「先给基准率」
  在同一个问题上给出相反的下一步。分歧根源是假设不同：本包假设反馈昂贵、能力圈是硬约束，
  所以用**离散分类**；`bayes` 假设概率能被结果打分，所以用**连续信念度**。
  两者不该被平均——顾问团按 `packs/bayes/pack.md`「冲突记录」里的四步裁决规则决定谁先说话
  （要点：写不出 0/1 判定标准 → 本包优先；能写出且决策可逆 → `bayes` 优先）。
- 与本包的启发式 6「别在信息盲区里做大决定」和 `bayes` 模型 3「先跑参照类」并**不**冲突：
  前者说"别在盲区里下注"，后者说"盲区里先找分布"，是同一步的两种说法。

## 压力测试（3 个域外问题，本包必须回答"我无效"）

1. Q：我该吃哪种降脂药？→ 本包应回答：**域外（medicine）**。能力圈原则在这里给出的唯一有效动作是
 "去找能负责的人"，不提供药物选择。
2. Q：孩子不想练琴，要不要逼？→ 本包应回答：**域外（child-development）**。误判心理学清单可以被拿来
 论证"别顺着他"，也可以论证"你在被被剥夺超级反应绑架"，两个方向都能凑——这正是本包在此无效的证明。
3. Q：项目要不要从 React 迁到 Next.js？→ 本包应回答：**域外（engineering-implementation）**。
 框架只能问"这是能力圈还是跟风"，迁移成本与技术判断需要一手专业评估。

## lint 自检（契约 12 项，逐项 pass/fail）

| # | 项 | 结果 |
|---|---|---|
| 1 | front matter 必填齐全，`auto-trigger: false` | pass |
| 2 | 6 个模型四件套齐全，失效条件为具体形态（非"仅供参考"） | pass |
| 3 | 每条证据带等级 + 出处指针；无出处断言 0（未核金句不进证据行） | pass |
| 4 | `domain-na` 非空（6 项） | pass |
| 5 | 未证实内容标 `verified: false` 或降为记忆锚点（激励金句、三筐法、每年杀观点） | pass |
| 6 | 无群体化断言作为事实陈述 | pass |
| 7 | 无造神表述：诚实边界写明其技术判断记录不佳、把复杂成功归为多变量 | pass |
| 8 | 版权：`sources/links.md` 只放指针与短句，无大段原文 | pass |
| 9 | `guardrails: [financial]` 已按契约展开 | pass |
| 10 | 冲突表非空（self / bayes / alan）+ 裁决顺序 | pass（顺序本身写在 `packs/bayes/pack.md`，本包冲突记录指向它） |
| 11 | 压力测试 3 问在本文件末尾 | pass |
| 12 | 无任何外发语料要求（无 embedding/SaaS/云端） | pass |
', '23e36c8145a38319', now(), 'public');
insert into mem.preset_registry (key, kind, ref, group_name, note, updated_at) values ('preset:presets/pack/packs/munger/pack.md', 'doc', 'presets/pack/packs/munger/pack.md', 'pack', 'seed', now());
insert into mem.doc (path, kind, title, body, hash, updated_at, visibility) values ('presets/pack/packs/registry.md', 'preset', '包登记表（registry）', '# 包登记表（registry）

> 本表只登记**实际存在**的包。计划中的不算存在。
> 此文件是**官方发布列表**；你自己的包登记在你数据仓库的 `packs/registry.md` 里，不要提交到这里。

## 已发布

| slug | kind | version | evidence | domain-fit | 维护 | 状态 |
|---|---|---|---|---|---|---|
| `self` | self | 由季度编译生成 | A/B（你的实际记录） | 全部（你自己的行为） | 用户 + agent | 契约内置，非预制 |
| `munger` | person | 0.1.0 | **B** | decision, investing, cognition, self-audit | official | experimental |
| `bayes` | method | 0.1.0 | **A**（引文元数据） | decision, forecasting, self-audit, risk-sizing | official | experimental |
| `_template` | — | 0.1.0 | — | — | official | 模板，不用于分析 |

`munger` 0.1.0 的承重限制（按契约）：全部证据为第三方转载讲稿与书籍章节指针，**纸本页码未核**。
可以进决策顾问团，但**不得**作为逐字引语来源；`verified: false` 的金句（激励金句、三筐法）
只能当记忆锚点。升到 A 需要用户提供纸本段落页码，见 `packs/munger/sources/links.md`。

`bayes` 0.1.0 的承重限制：A 级的含义是**引文条目可定位**（刊名/卷/页/DOI 已核），不是原文逐字已读。
可进顾问团；但① 任何分解式、页码、实验数字都不得对外引用；② 模型 6（时间平均 vs 期望值）来自
**非共识学派**，输出时必须带上这一句；③ 包内所有工程参数（n≥20、步长 0.2）为自设，`verified: false`。
`bayes` 与 `munger` 在"判断不了的事该不该放下"上是**真分歧**，裁决规则见
`packs/bayes/pack.md` 的「冲突记录」——顾问团必须输出分歧表，不得平均两方结论。

## 自建包放哪

人物包、方法论包都是数据文件，不属于内核。做法是在你自己的数据仓库里复制模板：

```bash
cp -r packs/_template ~/life/packs/<slug>
```

然后只在自己的 `packs/registry.md` 登记。**内核仓库不收录个人包**：一个人物的蒸馏结论
带窗口快照与证据等级，换个人就不成立，混进公共列表会误导别人。

## 回流的条件

想把自建包回流给社区：目录原样保留（`packs/<slug>/`），附 lint 12 项 pass 记录与
压力测试 3 问的结果。**不接受缺少失效条件的包**，也不接受把未证实数字当事实的包。

维护方式与 issue 模板见仓库根 `README.md`。
', '7ddb3e911a24ad68', now(), 'public');
insert into mem.preset_registry (key, kind, ref, group_name, note, updated_at) values ('preset:presets/pack/packs/registry.md', 'doc', 'presets/pack/packs/registry.md', 'pack', 'seed', now());
insert into mem.doc (path, kind, title, body, hash, updated_at, visibility) values ('presets/skill/AGENTS.md', 'preset', 'AGENTS.md · 内核仓库', E'# AGENTS.md · 内核仓库

> 给任何在此仓库工作的 agent（Codex / Claude Code / Cursor / opencode / Gemini CLI / OpenMausBot）。
> **先读这一页，再动手。**

---

## 这个仓库是什么

**内核（L0）**：结构件、采集协议、节律、记录 schema、隐私护栏、模型包模板、脚手架。

它**不含任何个人数据**。个人语料在用户自己的私有数据仓库里（L1），由 `scripts/init.mjs` 生成。
所以在这个仓库里：

- 可以改规则、改 schema、改模板、改脚手架、加官方包
- **不可以**放任何真实的人名、健康数字、账号、数据库连接串、私人复盘
- **不可以**把 `examples/` 里的虚构样例改成真实案例

这条边界是仓库能公开的唯一原因。一旦混入真实数据，换谁都无法回收。

## 三层职责

| 层 | 在哪个仓库 | 放什么 | 谁维护 |
|---|---|---|---|
| L0 kernel | 本仓库 | 规则、schema、模板、脚手架、官方包 | 公开维护 |
| L1 corpus | 用户的私有仓库 | 六类一等公民记录，UTF-8 Markdown | 用户自己 |
| L2 packs | 用户仓库 `packs/` | self（自编译）+ 借来的框架 | 用户自己 |

**内核给裁判规则，包给裁判结论。冲突时结构件优先。**

## 文件地图

```
SKILL.md              七段协议，agent 的入口
kernel/               规则与协议
  principles.md       12 条结构件，每条带失效条件
  record-types.md     六类记录与字段
  capture.md          20 秒规则 / 8 槽位 / 隐私分级
  cadence.md          日 / 周 / 月 / 季的硬节律
  coord.md            多智能体协作：五段状态机 + 四段流转与落库判据
templates/            八种记录的空白模板
packs/                官方包（munger、bayes）+ 模板 + 登记表
examples/             可复现样例，语料是虚构的
scripts/              零依赖 Node，全部住在内核里（用户库不留代码副本）
  lib.mjs             共享库：找仓库 / 解析 front matter 块 / 切词 / 重建索引
  init.mjs            生成语料仓库（幂等，不覆盖已有文件）
  capture.mjs         唯一写入入口：算 id、按月×工具分片、隐私路由、重建索引
  search.mjs          全文检索（中文二元切分，带 --selftest 阳性对照）
  q.mjs               具名结构化查询（到期决策 / 低置信信念 / 断链 / secret 越界…）
  recall.mjs          跨会话记忆召回（"我以前怎么想的"）
  check.mjs           语料体检（断链、重复 id、缺 falsifier、secret 越界；带 --selftest）
  lint-packs.mjs      包结构自检（12 项，带 --selftest 阳性对照）
  score.mjs           内核九维结构分（棘轮闸门）
```

## 常用命令

```bash
node scripts/init.mjs ../my-life --time 22:30   # 生成一个数据仓库
node scripts/lint-packs.mjs ../my-life          # 检查 packs 结构是否合契约
node scripts/score.mjs --min 85                 # 内核结构分闸门

# 内核脚本对语料仓库的全部操作（都在语料仓库目录里跑，或用 --vault 指定）
node <内核>/scripts/capture.mjs "内容" --topic 主题     # 写
node <内核>/scripts/search.mjs "词"                    # 全文
node <内核>/scripts/q.mjs list                         # 结构化查询
node <内核>/scripts/recall.mjs "问句"                   # 记忆召回
node <内核>/scripts/check.mjs                          # 体检
```

全部零依赖的 Node 标准库，不需要 npm install。

## 改规则时的硬约束

1. **每条断言必须带证据等级与推翻条件。** 没有 falsifier 的规则不许进 `kernel/principles.md`。
2. **改 schema 要向前兼容。** 已有数据仓库里的记录不能因为内核升级而读不出来；必要时写迁移说明进 `CHANGELOG.md`。
3. **模板与契约同步改。** 改了 `record-types.md` 的字段，`templates/` 对应文件必须在同一个提交里改。
4. **样例必须虚构。** 新增 `examples/` 内容时明确写出“语料是虚构的”。
5. **不引入运行时依赖。** 保持纯 Markdown + Node 标准库，这是“换模型也能接手”的前提。

## 提交前自检

```bash
# 1. 没有个人数据混进来
git diff --cached | grep -Ei "password|token|@|/Users/|C:\\\\\\\\Users|mysql://|ssh-rsa"
# 2. 包结构合规
node scripts/score.mjs --min 85
```

第二条是结构分闸门，低于 85 就别提交。
', '4c62474236ae2e54', now(), 'public');
insert into mem.preset_registry (key, kind, ref, group_name, note, updated_at) values ('preset:presets/skill/AGENTS.md', 'doc', 'presets/skill/AGENTS.md', 'skill', 'seed', now());
insert into mem.doc (path, kind, title, body, hash, updated_at, visibility) values ('presets/skill/NOTICE.md', 'preset', '出处与版权提示（NOTICE）', '# 出处与版权提示（NOTICE）

## 本仓库的原创部分

`SKILL.md`、`kernel/`、`packs/`（契约、registry、模板）、`templates/`、`scripts/`、本文档与
`README.md` 的原创内容，采用 **MIT License**（见 `LICENSE`）。

## 设计灵感与出处

内核里的若干结构件，灵感来自 2026-10-09 一场公开访谈中提出的"把生活 AI 化"实践，
具体是三点主张：

1. 数据存在自己手里的文件里，**换模型也能接手**；
2. 所有原始材料（照片、录音、手环数据）统一整合，让 AI 出日报；
3. **机器读得懂才值钱**——没被 AI 读到的记录等于不存在。

这些主张被本仓库改写成了**中立的结构件与协议**（探图、可逆性、证据分级、节律、隐私分级），
不含任何人的原话、不含访谈转录、不含语录汇编，也不代表、不背书任何被提及的个人或机构。
提及灵感来源只为交代出处，不构成合作、认可或代言关系。

## 模型包（packs/）的版权规则

- **本仓库不收录第三方受版权保护的原文**。计划中的人物包只写"蒸馏后的结论 + 出处指针"，
  原文由用户自行取得与保存。
- 每个包必须在自己的 `pack.md` 里声明：取材窗口、材料清单与证据等级、`license` 字段。
- 用户把包发布回社区时，需自行确认不含超范围引用。契约第 8 条 lint 项会检查这一点。
- 人物包涉及**姓名权与肖像/名誉权益**：包必须是"基于公开内容的分析框架"，
  不得暗示本人认可，不得用于冒充本人发表新主张、不得用于商业背书。
- 涉及医疗（如传统医学类）、法律、投资的人物或流派材料：只作思维框架，**不得转述为诊疗方案、
  处方、剂量或具体投资建议**；未证实数据必须显式标注。契约有强制护栏章节。

## 脱敏约定

脚手架生成的仓库默认把 `secret/` 与 `index/` 排除在 git 之外。若用户在自己的语料里贴入了
邀请码、账号、证件号等，属于用户自己的数据，本仓库不接触；但 agent 在生成对外产出前
必须执行 `PRIVACY.md` 第 3 节的泄露扫描。

## 非专业建议声明

本项目不提供医疗、法律、投资、心理治疗建议。所有健康、金钱、法律相关输出都是
"框架 + 需专业确认的检查清单"，不能替代持专业人士的意见。紧急情况请优先联系当地急救或危机支持服务。
', '000fc2b51973d3bf', now(), 'public');
insert into mem.preset_registry (key, kind, ref, group_name, note, updated_at) values ('preset:presets/skill/NOTICE.md', 'doc', 'presets/skill/NOTICE.md', 'skill', 'seed', now());
insert into mem.doc (path, kind, title, body, hash, updated_at, visibility) values ('presets/skill/PRIVACY.md', 'preset', '隐私硬约束（PRIVACY）', '# 隐私硬约束（PRIVACY）

> 这个仓库处理的是一个人一生中最敏感的数据。以下条款是**协议的一部分**，不是免责声明。
> agent 在用户语料仓库内工作时必须遵守；违反任何一条视为实现缺陷，欢迎提 issue。

## 1. 本地优先，零外发

- 语料只存在于用户自己的磁盘与用户自己配置的私有 git 远端。
- 本 skill **不发起任何网络请求**：没有遥测、没有统计、没有更新检查、没有崩溃上报。
  内核升级由用户主动 `git pull` 完成。
- 禁止把语料内容发送到任何第三方：embedding 服务、云同步、剪贴板工具、
  **联网搜索的 query 里也不得包含语料片段**。需要检索外部信息时，query 只能使用
  脱敏后的通用描述，并向用户说明问了什么。
- 维护者无法访问任何用户的仓库，因为不存在把仓库交给维护者的通道。

## 2. secret 分级（默认降级清单）

`priv: secret` 的内容：不进日报、不进索引、不进 git、不进任何对外产出。

以下**默认按 secret 处理**，除非用户显式上调：
- 可识别的第三方身份信息（姓名+身份要素、同事/客户/伴侣的可识别细节）
- 性、精神疾病、传染病、成瘾、遗传病等诊断
- 身份证件号、账号、密钥、税号
- 精确住址与可反推的实时位置
- 雇主未公开的内部信息

其他健康趋势数字（睡眠时长、体重、体脂、支出金额）默认 `private`：进本地私有 git，
可被日报与趋势分析引用。用户可随时升/降级，agent **不劝阻、不解释、不评论**。

**位置规则**：`.gitignore` 只排除整个 `secret/` 目录，不会识别散落在其它文件里的
`priv: secret` 块。所以 secret 内容只能写在 `secret/` 下，其它地方只留指针块
（`refs: ["[[sec-NNN]]"]` + 一句非敏感描述）。

## 3. 记录 ≠ 授权发布

- `priv: private` 的内容被用于任何对外产出（文章、分享、给第三方的摘要）前，必须**逐条单独确认**。
- 唯一例外：用户明确设置 `priv: public` 的内容。
- 对外产出前做一次泄露扫描：真实姓名、住址、公司名、账号、可反推的时间地点、他人可识别细节。

## 4. 关于"云端模型"的现实提醒

用户把语料交给云端 agent（Claude/Codex/Gemini 等）时，内容会经过该模型提供商，
受其数据政策约束。这是用户的选择，本 skill 无法替用户免除，但要求：
- agent 不得主动把语料粘进任何联网工具、网页表单、URL、共享会话。
- 对 `secret/` 目录，agent 不得读取后写入任何外部位置；默认不读取，除非用户点名。
- 建议重度敏感用户：只在本地模型（离线 runtime）里做蒸馏，云端 agent 只做倾倒与检索。

## 5. 第三方与合规

- 不记录未经同意的他人敏感信息；他人隐私默认降级为 secret 或不入库。
- 允许**永久不记录**：任何"记下来会伤害别人"的内容，不记录是正确行为，不算语料缺失。
- 多设备：本 skill 不提供同步。用户自行使用私有 git 远端；同一文件多端并发修改时，
  以 `inbox/` 追加块 + 人工/agent 合并为准，不自动 force push。
- 删除权：删除 markdown 文件即删除数据；`index/` 与 `reviews/` 是派生物，可整目录删除重建。
  已推送到远端的历史仍存在于 git 历史中——需要彻底清除时，用户必须重写历史或换仓库，
  这一点在项目设计上被明示，不假装"删掉就没了"。
- 退出成本恒为零：删掉 skill 目录，仓库仍是纯文本；不做任何格式绑架或专有导出。

## 6. 给企业/团队用户的提示

若员工用这套结构做工作相关记录，语料里可能含商业秘密。企业场景请额外要求：
私有远端归属企业、禁用个人云同步、并明确离职时的数据处置。本 skill 不内置任何企业策略。
', '3fdb30b534ac27b9', now(), 'public');
insert into mem.preset_registry (key, kind, ref, group_name, note, updated_at) values ('preset:presets/skill/PRIVACY.md', 'doc', 'presets/skill/PRIVACY.md', 'skill', 'seed', now());
insert into mem.doc (path, kind, title, body, hash, updated_at, visibility) values ('presets/skill/README.md', 'preset', 'ai-native-self · 个人 AI 原生基座', E'# ai-native-self · 个人 AI 原生基座

> 「AI 只能读懂机器读得懂的东西。没被 AI 读到的记录，等于不存在。」

**把你自己的思想、决策、吃喝拉撒，变成 AI 读得懂、蒸馏得动、换模型也能接手的语料。**
这不是笔记软件，是一个**只给你自己用的认知流水线 + 可插拔的思维框架插槽**。

纯 Markdown + git。没有数据库、没有向量库、没有账号、没有云。

- 读法：`SKILL.md` 是协议，`kernel/` 是硬规则，`templates/` 是字段模板
- 用法：clone 下来，一条命令生成你自己的私有语料仓库，然后只管往里倾倒

## 5 分钟上手

```bash
git clone https://github.com/ysyluminous/ai-native-self.git ai-native-self-kernel
cd ai-native-self-kernel
node scripts/init.mjs C:\\work\\my-life --priv private
node adapters/install.mjs --vault C:\\work\\my-life --force
```

1. 内核只放方法，私有库只放你的数据。
2. 技能自动装进 Claude Code / Trae / Trae CN / WorkBuddy / Cursor / Codex / OpenCode。
3. 开新会话说「记一下：……」再问「我以前定过什么」，能答上就通了。

完整步骤、验证方法、换机器和可选的对话/数据库同步见
[`docs/getting-started.md`](docs/getting-started.md)。

---

## 30 秒理解

| 传统 PKM / 云端 AI 记忆 | ai-native-self |
|---|---|
| 你负责整理、分类、打标签 | 你只管倾倒，AI 负责归档（20 秒规则） |
| 记了就躺在文件夹里 | 日 / 周 / 月 / 季硬节律蒸馏，复盘不出动作视为未完成 |
| 存在某家云上，换工具就丢 | 纯 Markdown + 你自己的私有 git，换模型也能接手 |
| AI 记忆在它那边，不可审计 | 每条断言带证据等级、置信度、推翻条件 |
| 内置一套"正确"的方法论 | 内核中立：思维内容是可插拔的模型包 |

一句话：**别的工具帮你把别人蒸馏成 skill，这个项目帮你把自己蒸馏成语料。**

## 三层架构：职责不混

```
L0 kernel  内核（本仓库，公开，只读）     结构件 / 采集协议 / 节律 / schema / 隐私护栏
L1 corpus  语料（你的私有仓库，不在这）   唯一真相源，六类记录，UTF-8 Markdown
L2 packs   模型包（可插拔）              self（自己编译的）+ 借来的框架
派生物      reviews/ index/             随时删除重建，永远不是真相源
```

**内核给裁判规则，包给裁判结论。冲突时结构件优先。**

这个仓库只装 L0。你的数据在你自己的仓库里，永远不进这里 —— 这是它能公开的唯一原因。

## 真实使用数据（截至 2026-11-09）

这不是演示仓库。L1 语料是我自己在用的，从 2026-10-17 记到今天，连续 24 天。

| 实测项 | 现在的数字 |
|---|---|
| Markdown 记录 | 80 个文件 · 7,698 行 · 1.03 MB |
| 实体页 | 32 页：13 个对标账号、10 份人物/文档、6 个项目、我自己、GitHub、数据库 |
| 决策 | 9 条，每条带可逆性、最坏值、复盘日期 |
| 产出 | 9 份（方法论、执行方案、检查清单） |
| 原件 | 14 份（播客转写、帖子存档、参数摘录） |
| 思维包 | 3 个在用：bayes、munger、sun-yuchen |
| 派生索引 | 74 个文件 → 643 块 |

**还没填的三格，照实写**：`metrics/` 还没建，体重、睡眠这些数字仍在别的系统里；`beliefs/` 是空的；周复盘只跑过 1 次。

写缺口比只写成绩有用：这三个空格说明项目现在处在第几周，而不是第几版。

### 别的工具怎么搬进来

不搬家。每个系统原地不动，只挂一条只读通路，结论落回 Markdown：

| 来源 | 接法 | 现在多少 |
|---|---|---|
| 智枢 PostgreSQL | docker exec 只读查询 | scene_tool 217 条 |
| jeecg_ysy MySQL | 只读连接，按需查表 | 内容表 4 张 |
| 笔记镜像 | 本地 SQLite | 6,780 条 |
| X 爆款素材库 | 每日抓取后只读 | 5,512 条 |
| Hindsight 记忆 | 本地 HTTP | 连通 |
| 本地 27B | OpenAI 兼容接口 | 连通 |

只有一条规则：**外部系统只读，写回语料的只有结论**。

所以换掉其中任何一个，Markdown 一个字都不用动。这就是「换工具不丢」的具体做法，不是口号。

### 工作与生活怎么分

不建两套库，同一套 schema，用实体前缀分域：

```
ent-repo-*   项目、代码仓库
ent-self-*   我自己的账号
ent-x-*      对标的 X 账号
ent-doc-*    读过的文档、拆过的人
```

判断标准不是「这条算工作还是生活」，而是「以后 AI 会不会拿它做判断」——会，就进库；不会，留在原地。

生活记录走 `inbox/` 的 Event；数字（体重、睡眠、运动）归 `metrics/`，这一格还没建，见上。

## 安装

```bash
# 方式一：作为 Agent Skill 安装（Codex / Claude Code / Cursor / Gemini CLI / opencode）
npx skills add ysyluminous/ai-native-self

# 方式二：直接 clone 到 skill 目录
git clone https://github.com/ysyluminous/ai-native-self ~/.codex/skills/ai-native-self
```

然后在任何目录生成你自己的语料仓库：

```bash
node ~/.codex/skills/ai-native-self/scripts/init.mjs ~/life --time 22:30
```

脚手架是**幂等**的：不覆盖任何已有文件，重复跑只会补缺。

### 接进 WorkBuddy / Trae / Cursor / Claude Code / Codex

同一个语料库，所有工具共用一份协议。装一次，协议改一处全生效：

```bash
node adapters/install.mjs --vault ~/life
node adapters/install.mjs --vault ~/life --force   # 协议更新后重渲染
```

它只做两件事：把 `adapters/SKILL.md.tmpl` 渲染进各工具的 skills 目录；给支持常驻指令的工具追加一段指针。

| 工具 | skill 落点 | 常驻规则 |
|---|---|---|
| Claude Code | `~/.claude/skills/` | `~/.claude/CLAUDE.md`（脚本自动写） |
| Codex | `~/.codex/skills/` | `~/.codex/AGENTS.md`（脚本自动写） |
| WorkBuddy | `~/.workbuddy/skills/` | `~/.workbuddy/SOUL.md`（脚本自动追加） |
| Cursor | `~/.cursor/skills/` | 设置 → 用户规则，贴下面这段 |
| Trae | `~/.trae/skills/` | 设置 → 用户规则，贴下面这段 |

Trae / Cursor 的规则不在文件里，安装完把这段贴进「用户规则」（路径换成本机的）：

```text
我的个人事实、决策、笔记、产出都在 /Users/me/life。
查用 node <内核目录>/scripts/search.mjs / q.mjs / recall.mjs；写只用 node <内核目录>/scripts/capture.mjs "内容" --tool <工具名> --topic 主题。
定下方案、跑通流程、产出文件，结束前必须落库。
```

**多工具同时写不会撞车**：写入只走内核的 `scripts/capture.mjs`，每个工具写自己的分片
`inbox/YYYY-MM.<tool>.md`，只追加不改历史块，写完自动重建索引。分片按「月 × 工具」，
检索对 `inbox/*.md` 一视同仁——所以并发写入不需要任何锁。

**交接物只认三样**：文件绝对路径、`projectId` / `nodeId` 这类外部 ID、验收结论。聊天记录不算。

## 五分钟上手

```bash
cd ~/life
git init
```

打开 agent，说：

```
记一下：今天跟供应商谈崩了，对方要预付 50%，我没答应
```

它会做三件事，在同一条回复里：

1. 在 `inbox/2026-H2.md` 追加一条 Event（不追问、不评判）
2. 把出现的实体、决策、数字分别落到 `entities/ decisions/ metrics/`
3. 回一句进度：「已归档 3 条，1 个决策待补最坏值」

之后每天 30 秒倾倒，第四周说「周复盘」，第十二周说「季度编译我」。
节律写在 [`kernel/cadence.md`](kernel/cadence.md)：复盘不收敛到一个可检查的动作 + 一个检查日期，就算没做完。

## 目录结构

```
<你的语料仓库>/
├── inbox/          Event：唯一倾倒入口，按月分片只追加（旧库的半年一文件继续被识别）
├── entities/       人、组织、项目、资产、地点（一个实体一页）
├── decisions/      一决策一文件：可逆性、开图、最坏值、复盘日期
├── beliefs/        你自己的认知：证据等级、confidence、推翻条件
├── artifacts/      产出：文章、代码、作品
├── metrics/        数字台账：体重、睡眠、支出、心率，一行一观测
├── reviews/        派生物：日 / 周 / 月 / 季
├── attachments/    原件：截图、账单、录音转写
├── packs/          模型包：self/ + 借来的
├── secret/         默认 git 排除：不进 git、不进索引、不进日报
└── index/          派生索引，可删可重建
```

写入只有一个入口，读有三个：`capture.mjs` 写、`search.mjs` 全文、`q.mjs` 结构化、`recall.mjs` 记忆召回。
脚本住在**内核**里，不在你的语料仓库里——内核升级不影响数据，也不会在你的库里留下代码副本。

字段定义在 [`kernel/record-types.md`](kernel/record-types.md)，空白模板在 [`templates/`](templates/)。

## 六类一等公民

| 类型 | 回答什么问题 | 关键字段 |
|---|---|---|
| Event | 那天发生了什么 | 时间、原文、refs |
| Decision | 我怎么定的，能不能反悔 | 可逆性、最坏值、review_on |
| Entity | 这个人/项目到哪一步了 | 关系、状态、最近接触 |
| Belief | 我凭什么这么想 | 证据等级、置信度、**推翻条件** |
| Metric | 身体和钱到底怎么走的 | 指标、值、单位、测量方式 |
| Artifact | 我做出过什么 | 标题、外链、关联决策 |

每条记录一个块，块首是 YAML front matter —— 所以 `grep` 就能定位，不需要数据库。

## 思维框架是可插拔的

官方随仓库带两个包，复制进你的仓库就能用：

```bash
cp -r packs/bayes ~/life/packs/
cp -r packs/munger ~/life/packs/
node scripts/lint-packs.mjs ~/life      # 结构自检，12 项
```

包的登记与限制见 [`packs/registry.md`](packs/registry.md)：证据等级是 B 的包不得当逐字引语，
带失效条件的包才收。想建自己的包，从 [`packs/_template/pack.md`](packs/_template/pack.md) 开始。

## 可测评 · 可迭代

这个仓库自己给自己打分：

```bash
node scripts/score.mjs          # 九维结构分，0–100
node scripts/score.mjs --min 85 # 低于阈值退出码 1，可挂 CI
node scripts/init.mjs /tmp/demo --no-git   # 冒烟：能不能生成一套干净仓库
node scripts/check.mjs --selftest          # 语料体检的阳性对照：脏仓库必须报出 7 类缺陷
node scripts/lint-packs.mjs examples/life-repo
```

**分数只升不降。** 每轮只改一个维度，改完独立评分，涨了保留、掉了 `git revert`。
完整规则见 [`docs/evolution.md`](docs/evolution.md)。当前基线写在里面，随时可复算。

## 跨工具共享

同一个问题不该问两遍。一份命令装好，之后所有工具共用一套记忆：

```bash
node scripts/setup.mjs --vault "<语料库路径>" --install-deps --tasks
```

三份文档说明边界与运行方式：

- [`docs/shared-memory.md`](docs/shared-memory.md)：真源分层、PG16 `mem` schema、同步管线、上下文预算、工具合规契约。
- [`docs/flywheel.md`](docs/flywheel.md)：数据飞轮四条链路、每天自检、一条命令安装。
- [`docs/task-registry.md`](docs/task-registry.md)：定时任务跨工具备份与迁移（WorkBuddy / OpenMausBot / Windows）。
- [`docs/history.md`](docs/history.md)：`omnihist` 作为公开子技能，怎么采集 16 类工具、查询与定时同步。
- [`docs/zhishu-search.md`](docs/zhishu-search.md)：智枢业务数据与检索服务。

硬规则只有一条：**先查库，再问人**。查到就带定位直接用；三步都没有，才允许问用户。

## 它不做什么

- 不帮你写内容，不替你判断，不替你决定 —— 它只保证你的记录被诚实读到
- 不联网、不上传、不做 embedding、不调用任何第三方服务
- 不内置任何"正确"的价值观；名人类的包不自动触发
- 不替代医生、律师、投资顾问；涉及这些领域只作思路框架

## 隐私

硬约束见 [`PRIVACY.md`](PRIVACY.md)：本地优先、绝不外发语料、`priv: secret` 不进日报/索引/git。
这个仓库本身不含任何个人数据；你在自己的私有仓库里写的一切，也永远不会回到这里。

## 多智能体协作

一件事从想法走到人确认，结构在 [`kernel/coord.md`](kernel/coord.md)：五段状态机、一段一个 owner、
亲和度优先、决策靠接力、完成与人确认分离。实现（共享库、认领、心跳、决策表）放在私有语料仓库的 `scripts/coord/`。

## 贡献

- 改规则：每条断言必须带**证据等级**与**推翻条件**，缺了不收
- 改 schema：必须向前兼容，并在 [`CHANGELOG.md`](CHANGELOG.md) 写迁移说明
- 改模板：与 `kernel/record-types.md` 在同一个提交里改
- 提交前：`node scripts/score.mjs --min 85` 必须过；动过 `packs/` 规则的话，再在自己语料仓库上跑一次 `node scripts/lint-packs.mjs <你的语料仓库>`
- 样例必须虚构；真实用户数据不许进 `examples/`

细读 [`AGENTS.md`](AGENTS.md)，那是给 agent 的贡献指南。

## 许可证

MIT。见 [LICENSE](LICENSE)。

评测与进化机制受 [darwin-skill](https://github.com/alchaincyf/darwin-skill)（MIT）与微软研究院
SkillLens / SkillOpt 的思路启发，用于本项目的结构评分与棘轮回滚。
', '657634553271b6af', now(), 'public');
insert into mem.preset_registry (key, kind, ref, group_name, note, updated_at) values ('preset:presets/skill/README.md', 'doc', 'presets/skill/README.md', 'skill', 'seed', now());
insert into mem.doc (path, kind, title, body, hash, updated_at, visibility) values ('presets/skill/SKILL.md', 'preset', 'AI-native self · 个人 AI 原生基座', E'﻿---
name: ai-native-self
description: |
  Personal AI-native knowledge base: turn your own life — events, decisions, thoughts,
  health and money data — into git-versioned Markdown an AI can read, distill, and recall.
  Use when the user wants to log/record/dump daily events, archive a decision, run a weekly
  or monthly review, audit their own beliefs, look up something from their past, install or
  author a thinking-model pack (Munger, Nan Huaijin, Nian Haixia, or their own), back up or
  migrate their life data, or bootstrap a personal life-data repo.
  Triggers on: 「记一下」「今天…」「帮我决策」「这个怎么决定」「先开图」「周复盘」「月度信念审计」
  「把我的记录整理进库」「查我以前怎么想的」「装一个芒格模型包」「给XXX建一个包」「备份人生数据」
  「初始化我的人生仓库」, "log this", "file this", "should I decide", "review my week",
  "audit my beliefs", "back up my life data", "set up my life repo", "install a pack".
  Do NOT use this skill to answer a general question that has nothing to do with the user''s
  own records, corpus, reviews, decisions-in-repo, or model packs. A pack invoked by name
  (e.g. 「用芒格的视角」) follows that pack''s own dual-mode rules, not this skill''s voice.
license: MIT
compatibility: Codex, Claude Code, Cursor, Gemini CLI, and other Agent Skills-compatible runtimes
metadata:
  author: ai-native-self
  repository: https://github.com/ysyluminous/ai-native-self
  version: 0.2.0
  storage: Markdown + git + grep (no DB, no embedding, no lock-in)
  layers: kernel(read-only) / corpus(user-owned) / packs(pluggable)
---

# AI-native self · 个人 AI 原生基座

> 一句话：**你只管倾倒，AI 负责归档、蒸馏、召回、质疑。**
> 这个 skill 只提供操作系统。思维内容来自可插拔的模型包，不绑定任何一个人。

## 先读：三层边界（不能混淆）

| 层 | 归谁 | 位置 | 可否被写 |
|---|---|---|---|
| **kernel 内核** | 本仓库维护者，版本化 | 本 skill 目录（只读） | 只读。用户 `git pull` 升级，数据不动 |
| **corpus 语料** | 用户所有，私有 git 仓库 | 用户指定的数据仓库 | 唯一真相源，纯 Markdown |
| **packs 模型包** | 维护者或用户自建 | `packs/<slug>/`（数据仓库内） | 借来的框架，**永不**写进 `beliefs/` |

派生物（日报、周报、索引、摘要）可以随时删除重建，**永远不是真相源**。
内核升级 ≠ 数据迁移：任何升级都不得要求用户重写已归档的记录。

## 使用边界与安全（先读）

- 本 skill 不是医疗、法律、投资、心理治疗服务。涉及身体指标、用药、法律义务、投资决策时，
  只给"框架 + 需要专业确认的清单"，并明确标注这一点。
- **AI 读不到 = 不存在**；但**AI 写下的推断 ≠ 用户的事实**。任何从语料推断出的结论都要标
  `inferred`，并在写入 `beliefs/` 前征得用户确认。
- 语料是用户一生中最敏感的数据。硬约束见 `PRIVACY.md`，核心三条：本地优先、绝不外发语料、
  `priv: secret` 的内容不进日报、不进索引、不进 git（默认）。
- 模型包（包括名人类）一律**不自动触发**；只有用户点名或显式说"用某个包"才启用。
  双模式与角色扮演的护栏由该包自己声明。
- 不允许用记录代替行动：每次复盘必须收敛到**一个可检查的动作 + 一个检查日期**。

## 禁止清单（违反即停止）

破坏性操作一律不做，除非用户当次明确要求并说明目标：

- `rm -rf`、`git reset --hard`、任何 `--force` 推送 —— 回滚一律用 `git revert`
- 把数据仓库推到**公开仓库**；语料只进私有远端
- 把密码、令牌、连接串写进任何文件（只读环境变量）
- 批量改写或删除 `inbox/` 历史块
- 静默跳过失败：出错必须报出来，不吞异常
## 启动（首次运行，三问后开工）

1. **数据仓库在哪**：让用户给一个本地路径（默认 `~/life`）。没有就创建。
   运行脚手架：`node <skill>/scripts/init.mjs <path>`，然后 `git init`。
   装进各工具：`node <skill>/adapters/install.mjs --vault <path> --force`；完整步骤见 `docs/getting-started.md`。
2. **隐私默认值**：`priv` 缺省是 `private`（本地 git 提交）还是 `secret`（不提交）？默认 private。
3. **日节律时间**：用户什么时候愿意花 30 秒（如每晚 22:30）。记进数据仓库根的 `AGENTS.md`。

之后的所有协议都针对**那个数据仓库**执行。本 skill 目录只被读，不被写。
一次完整执行的记录可参照 `examples/council-run-2026-10-11.md`（检索→定性→探图→前提→顾问团→分歧表→落库）。

## 语料的六类一等公民

字段定义见 `kernel/record-types.md`，模板见 `templates/`。目录约定：

```
<life-repo>/
├── inbox/            # Event：唯一的倾倒入口，按半年一文件 inbox/2026-H2.md
├── entities/         # 人、组织、项目、资产、地点（一个实体一页）
├── decisions/        # 决策：一决策一文件，含可逆性、开图、最坏值、复盘日期
├── beliefs/          # 我自己的认知：带证据等级、confidence、推翻条件
├── artifacts/        # 产出：文章、代码、作品、教程（产出的索引，原文可外链）
├── metrics/          # 数字台账：体重、睡眠、支出、心率、收入…一行一观测
├── reviews/          # 派生物：daily/ weekly/ monthly/ quarterly/（可整目录删除重建）
├── attachments/      # 原件：截图、账单、手环导出、录音转写（可 .gitignore）
├── packs/            # 模型包：self/（我自己的编译产物）+ <slug>/（借来的）
├── secret/           # 默认 .gitignore 排除：不进 git、不进索引、不进日报
└── index/            # 派生索引（如 SQLite FTS），同样不进 git
```

规则：**一条记录一个块，块首是 front matter**。这让 `grep` 就能定位，不需要数据库。
命名：`YYYYMMDD-<slug>` 作为 id，全局唯一、可排序、可反链。
主题用 front matter 的 `topic:` 列表（不用 `#` 井号标签，避免与 Markdown 标题冲突）。

## 协议一 · 采集（capture）

细则见 `kernel/capture.md`。

**写入只走一个入口**：`node <skill>/scripts/capture.mjs "<内容>" --topic <主题>`。它负责算 id、
按月×工具分片、隐私路由（`--priv secret` 直写 `secret/`）、追加块、重建索引。不要手拼 front matter。

1. 用户说任何"记一下 / 今天…"→ 追加一条 Event 到当期 `inbox/` 文件末尾。**不要重写历史块。**
2. **20 秒规则**：一次倾倒超过 20 秒就是设计错误。不追问细节、不做评判、不要求填表。
3. 用户倾倒完，AI 在**同一次回复里**完成归档：分类、打 tag、补 `refs`，把出现的实体/决策/
   数字分别落进 `entities/ decisions/ metrics/`，然后回一句"已归档 3 条，1 个决策待补最坏值"。
4. 原件（截图、账单、转写）落到 `attachments/YYYY/`，Event 里只留一行摘要 + 路径。
5. 永远不要在 inbox 里做道德评价。inbox 是永久私密区。

## 协议二 · 归档与写入

- 写入前先看是否已有同 id / 同实体的记录：**按业务键合并，不重复建页**（`entities/张三.md`
  只有一页，追加观测而不是新建）。
- `decisions/` 只在用户真的做了决定、或明确说"帮我决策"时创建。想→做之间，用 `status: pending`。
- `beliefs/` 的写入必须满足：有证据等级 + 有推翻条件 + 用户确认过措辞。
  借来的框架（packs）只能以 `refs: pack:munger` 关联，不写进 beliefs。
- 每次写入后跑一致性自检（见最后）。

## 协议三 · 蒸馏（节律）

细则见 `kernel/cadence.md`。用户可直接说触发语。

| 节律 | 输入 | 产出 | 硬约束 |
|---|---|---|---|
| 日 | 30 秒倾倒 | 可选日报 | 日报是派生物，丢了不心疼 |
| 周 | 7 天 inbox | `reviews/weekly/` + 实体更新 | 必须输出 1 个可检查动作 |
| 月 | 4 周 + 到期决策 | `reviews/monthly/` + 信念审计 | 必须列出"本月被推翻的信念" |
| 季 | 全部语料 | `packs/self/pack.md` 重编译 | 必须与上季度 self 做 diff |

**季度 self 包**是本 skill 的核心机制：从实际记录里编译出"我这季度真的按什么活"，
而不是我以为的我。它与用户装的借来包并列存在、可比对、可冲突，但只有被行为反复验证的信念
才能进 self 包。

## 问题路由（用户只提问，不要让他先跑命令）

用户问一句话时，先判断，再自己调用；不要把命令丢回给用户。

| 问题 | 走哪 |
|---|---|
| 个人事实、决策、以前怎么想 | `scripts/recall.mjs` |
| 在哪个 AI 工具里说过/做过 | `scripts/history.mjs` |
| 智枢推文、CMS、素材、协调任务/决策 | `scripts/zhishu.mjs` |
| 最近刚说/刚定的事 | 语料库 `scripts/feed.py --limit 10` |
| 曝光/分类/时间等统计 | 直接 SQL，不走检索 |
| 通用知识 | 不用检索 |

如果当前工具已接 `zhishu-search` MCP，优先调 `search` 工具；没有就运行对应脚本。查不到就说没找到，不要用模型常识补。

**主动推送**：定下结论、方案或取舍后，立刻在语料库运行 `node scripts/push.mjs "原文" --tool <名字> --type decision --topic <主题>`，
当场写进语料库并刷进 PG16 `mem`；定时同步只是兜底。

**硬规则：先查库，再问人。** 只要问题涉及用户自己的事实、决策、路径、账号、偏好，必须先跑
`recall.mjs` → `history.mjs` → `zhishu.mjs`；命中就直接用并给定位，三步都没有才允许问用户。
禁止把「请把仓库路径 / 数据库账号 / 之前怎么定的发我」丢回给用户。

**上下文预算**：一次回答最多引用 10 条决策（每条 ≤200 字）+ 5 条会话（只取标题、时间、片段），
总计 ≤2000 字；超过就只留结论 + 文件路径 / `conversation id`，全文用 `omnihist show` 按需看。

对话采集由公开子技能 `omnihist` 负责（独立仓库），内核只调用、不复制它的代码。新机器一条命令：
`node scripts/setup.mjs --vault <语料库路径> --install-deps --tasks`。

## 协议四 · 检索（grep 优先，无 DB）

**先用脚本，再退回 grep**：`scripts/search.mjs`（全文，中文二元切分）/ `scripts/q.mjs`（结构化：
到期决策、低置信信念、断链、secret 越界…）/ `scripts/recall.mjs`（"我以前怎么想的"）。
下面是它们的底层等价配方，脚本不可用时照抄；两者必须给出同样的命中。

约定与配方（全库检索默认排除派生物与私密区：`--exclude-dir=secret --exclude-dir=index --exclude-dir=.git`）：

- 按主题：`grep -rn "topic: .*money" inbox/ decisions/`
- 按时间：`grep -n "^date: 2026-10" inbox/*.md`
- 按实体：`grep -rln "张三" --include="*.md" .`
- 按反链：`grep -rn "refs:.*20261011-buy-house" --include="*.md" .`
- 低置信信念（待验证）：`grep -rn "^confidence: 0\\.[0-4]" beliefs/`
- 到期决策：`grep -rn "review_on: 202" decisions/ | sort`
- 分层主题（`career/switch`）：`grep -rn "career/switch" --include="*.md" .`

回答"我以前怎么想的"这类问题时的**强制顺序**：先 grep 语料 → 找到就引用原文与 id →
找不到就明说"库里没有这条记录"，不得用模型常识补一个答案冒充用户的历史。
**报告 0 命中之前先跑阳性对照**：查一条你确定存在的 id，确认检索链路活着。

**对话原文**：如果问题是"我在哪个工具里说过 / 聊过 / 让哪个 AI 做过"，先跑
`node scripts/history.mjs "<问句>"`（读 omnihist 收进来的 16 类工具历史），或
`node scripts/recall.mjs "<问句>" --history`，把语料结论和对话原文一起给出。
两者都返回 `source` 和 `conversation id`；要看全文用 `omnihist show <id>`。
没有 omnihist 库时明说"对话库还没装 / 没同步"，不要假装查过。

**智枢业务数据**：推文、内容、案例、素材、选题、协调任务/决策，跑
`node scripts/zhishu.mjs "<问句>"`。服务在 `127.0.0.1:8765`，没起来就先启动
`<repo>\\search\\run.py`。结构化统计（曝光、分类、时间）直接写 SQL，
不要绕检索。

## 协议五 · 决策

模板 `templates/decision.md`，结构件见 `kernel/principles.md`。流程：

1. **定性**：可逆（two-way door，快决）还是不可逆（one-way door，慢决）。不可逆 → 强制进入开图。
2. **开图**：列出需要的信息源与最小样本量（默认 ≥3 个独立来源），未达标只能得"暂缓"，
   不能得"就这样吧"。
3. **可控变量清单**：先列 100% 可控的，再谈外部条件。
4. **最坏值与可承受性**：写出最坏结果，以及"能承受吗"。不能承受 → 改方案，不改预期。
5. **前提检查**：睡眠、身体、现金流缓冲等执行前提不足时，结论降级为"待条件满足"。
6. **顾问团（可选）**：点名 2-4 个模型包，逐个套一遍，输出**分歧表**而不是平均结论。
   冲突必须显式呈现；不允许把互相矛盾的框架糊成一段正确的废话。
   两包给出相反结论时，**先查各包的裁决顺序**再决定谁先说话；顺序缺失或仍然平手 →
   把"两包在此分歧、且分歧取决于 <哪个假设>"本身作为结论报告给用户，不许代选。
7. **落库**：写 `decisions/YYYYMMDD-<slug>.md`，含 `review_on` 日期。到期自动进入月度审计。

## 协议六 · 模型包扩展（pack）

契约、必填字段、必备章节、禁止事项见 `packs/README.md`。要点：

- 新增一个包 = 用户说「给 XXX 建一个包」→ 按契约生成骨架 → 先声明需要的**材料等级**（A 原始可核验 /
  B 转述署名 / C 二手摘要），并说明只有 C 级材料时包会被标记为 `low-evidence`、不得用于决策依据。
- **装官方包**（`munger`、`bayes` 等随 skill 发布的包）：它们是**数据文件**，要复制进用户的数据仓库，
  不是独立 skill —— `cp -r <skill_root>/packs/bayes ~/life/packs/`。复制后包与语料同仓库、同备份、
  同一次 `git log` 可审计。升级 = 覆盖目录 + 在下次月审里主动对比新旧版本；已归档记录仍写当时的
  `pack:<slug>@<version>`，**历史不改写**。
- 每个模型必须四件套：一句话、证据（带等级）、应用条件、**失效条件与反例**。缺失效条件不许入库。
- 每个包必须有「诚实边界」章节：利益立场、时代局限、不可外推领域、二创污染。
- 包不得自动触发、不得写进 beliefs、不得把未证实数字当事实、不得作群体化断言。
- **证据等级 A 的两种含义不得混用**：人物/学派包的 A = 逐字可核的原件；
  方法/工具包的 A = 引文条目可定位（刊名/卷/页/DOI 一致），**不等于原文已读**。见 `packs/README.md`。
- `kind: method|tool|self` 的包**只有分析者模式**，不扮演任何人（契约第 6 条）。
- 入库要附 **lint 12 项 pass 记录**与压力测试 3 问结果；有冲突的包必须给**裁决顺序**，
  否则顾问团会在真分歧上卡住（例：`bayes` 与 `munger` 在"太难该不该放下"上的四步规则）。

## 协议七 · 备份与可移植

- 默认：数据仓库是**私有** git 仓库。远端由用户自己配（做法：私有 GitHub + 一个异地副本）。
- 每次季度审计做一次**恢复演练**：`git clone` 到临时目录，跑一遍 grep 配方，确认可读。
  没做过恢复演练的备份不算备份。
- 换 runtime/模型：只需把 skill 仓库重新 clone 到新位置，数据仓库不动。
- 导出：所有数据都是 UTF-8 Markdown，纯文本可被任何工具读；`attachments/` 原件保留原始格式。
- 明确不做：不上传到任何第三方服务、不做云端同步、不做账号体系。

## 一致性自检（每次批量写入后）

一条命令：`node <skill>/scripts/check.mjs`（`FAIL` 阻断提交，`WARN` 只提示节律与派生层；
`--selftest` 自带阳性对照）。下面是它执行的规则，脚本不可用时照此手工做一遍。

1. id 唯一：`grep -rho "^id: .*" --include="*.md" --exclude-dir=secret --exclude-dir=index . | sort | uniq -d` 应为空。
2. 孤儿反链：`refs` 指向的 id 是否存在。
3. `review_on` 是否落在未来（pending）或已被复盘（done）。
4. `beliefs/` 里每条都有 `falsifier`（推翻条件）与 `evidence`。
5. 派生物目录（`reviews/`）没有成为任何 `refs` 的目标（真相源不能依赖派生物）。
6. 阳性对照：自检脚本自己也要验证——先故意查一条已知存在的记录，确认检索链路活着，
   再报告"0 命中"。

## 已知失败模式与对策（这个 skill 真正在解决的问题）

| 坑 | 对策 |
|---|---|
| 摩擦太大，两周放弃 | 单一入口 + 20 秒规则 + AI 代劳归档 |
| 不知道记什么 | 8 个固定槽位，允许只填一个 |
| 记了不读，变成坟场 | 周/月/季是硬约束，复盘不出动作视为未完成 |
| 一上来搭大系统 | v0 只准用 inbox；第 4 周才开 decisions/beliefs |
| 工具锁定，换 AI 就丢 | 纯 Markdown + git，派生物可重建 |
| AI 顺着我说，强化幻觉 | 强制失效条件、分歧表、月度"被推翻信念"清单 |
| 隐私焦虑 | 本地优先 + secret 不入库 + `PRIVACY.md` 硬约束 |

## 版本与升级

- 内核与契约走 semver，见 `CHANGELOG.md`。语料 schema 只做**向后兼容**追加字段；
  破坏性变更必须附带迁移脚本，且不删用户数据。
- 已发布模型包升级不影响已归档记录（记录里保存的是当时的 `pack@version` 引用）。
', 'fc7f4df490086974', now(), 'public');
insert into mem.preset_registry (key, kind, ref, group_name, note, updated_at) values ('preset:presets/skill/SKILL.md', 'doc', 'presets/skill/SKILL.md', 'skill', 'seed', now());
insert into mem.doc (path, kind, title, body, hash, updated_at, visibility) values ('presets/skill/adapters/SKILL.md.tmpl', 'preset', '个人原生库 · 跨工具读写协议', E'---
name: ai-native-self-vault
description: |
  Read and write the user''s personal knowledge vault (an ai-native-self data repo) from any
  AI tool: WorkBuddy, Trae, Cursor, Claude Code, Codex, opencode.
  Use whenever the user wants to log/record something about their own life or work, archive a
  decision, look up what they decided before, or hand work between tools.
  Triggers on: 「记一下」「存进我的库」「归档一下」「查我以前怎么想的」「我之前定过什么」
  「我的原生库」「个人原生」「知识库」, "log this", "remember this", "what did I decide before".
  Do NOT use for general questions unrelated to the user''s own records.
---

# 个人原生库 · 跨工具读写协议

> 一个库，所有工具共用。**Markdown 是唯一真相**，索引和记忆库都是派生品，删了能重建。
> 脚本住在**内核**里，不在库里——所以内核升级不动数据，你的库里也不会长出一堆代码副本。

## 0. 库在哪

本文件由 `adapters/install.mjs` 渲染，两个路径已写死：

```
VAULT   = {{VAULT}}
KERNEL  = {{KERNEL}}
```

下面所有命令都在 vault 目录执行，脚本路径一律用 KERNEL。路径变了就重跑一次安装。

### 0.1 库还没建？

如果 `VAULT` 路径不存在，不要猜、不要往公开仓库里写个人数据。先让用户选一个目录，然后：

```bash
node {{KERNEL}}/scripts/init.mjs <用户选的路径> --priv private
node {{KERNEL}}/adapters/install.mjs --vault <用户选的路径> --force
```

装完让用户在新会话里说「记一下：……」和「我以前定过什么」各试一次。完整上手页是
`{{KERNEL}}/docs/getting-started.md`。

## 1. 先读，别急着问

```bash
cat 目录.md                                   # 分域导航（有的话）
node {{KERNEL}}/scripts/search.mjs "涨粉" --limit 8      # 全文检索（中文二元切分）
node {{KERNEL}}/scripts/q.mjs list                       # 结构化数据有哪些具名查询
node {{KERNEL}}/scripts/recall.mjs "笔记库在哪里 怎么用"  # 问跨会话记忆
```

三句话：**自己写过的话** → `search.mjs`；**表格型业务数据** → `q.mjs`；**"上次定过什么"** → `recall.mjs`。
三个都查不到，才能说"库里没有"，说完顺带跑 `search.mjs --selftest` 证明检索链路没断。

## 1.5 问题路由（用户只提问，不要让他先跑命令）

用户问一句话时，先判断，再自己调用；不要把命令丢回给用户。

| 问题 | 走哪 |
|---|---|
| 个人事实、决策、以前怎么想 | `node {{KERNEL}}/scripts/recall.mjs` |
| 在哪个 AI 工具里说过/做过 | `node {{KERNEL}}/scripts/history.mjs` |
| 智枢推文、CMS、素材、协调任务/决策 | `node {{KERNEL}}/scripts/zhishu.mjs` |
| 最近刚说/刚定的事 | `python {{VAULT}}/scripts/feed.py --limit 10` |
| 曝光/分类/时间等统计 | 直接 SQL，不走检索 |
| 通用知识 | 不用检索 |

如果当前工具已接 `zhishu-search` MCP，优先调 `search` 工具；没有就运行对应脚本。查不到就说没找到，不要用模型常识补。

**主动推送**：一旦定下结论、方案或取舍，立刻执行（不要等每小时同步）：

```bash
node {{VAULT}}/scripts/push.mjs "决定的原文" --tool <你的名字> --type decision --topic <主题>
```

它会把内容写进语料库并当场刷进 PG16 `mem`；定时同步只做兜底。下一句问题就能在别的工具里查到。

**硬规则：先查库，再问人。** 只要问题涉及用户自己的事实、决策、路径、账号、偏好，必须先跑
`recall.mjs` → `history.mjs` → `zhishu.mjs`；命中就直接用并给定位，三步都没有才允许问用户。
禁止把「请把仓库路径 / 数据库账号 / 之前怎么定的发我」丢回给用户。

**上下文预算**：一次回答最多引用 10 条决策（每条 ≤200 字）+ 5 条会话（只取标题、时间、片段），
总计 ≤2000 字；超过就只留结论 + 文件路径 / `conversation id`，全文用 `omnihist show` 按需看。

对话采集由公开子技能 `omnihist` 负责（独立仓库），内核只调用、不复制它的代码。新机器一条命令：
`node {{KERNEL}}/scripts/setup.mjs --vault {{VAULT}} --install-deps --tasks`。

## 2. 写，只走一个入口

```bash
node {{KERNEL}}/scripts/capture.mjs "这次的结论" --tool workbuddy --topic x-creator
node {{KERNEL}}/scripts/capture.mjs "决定先上域名再加口令" --tool trae --type decision \\
  --slug domain-first --review 2027-01-10 --topic zhishu
```

- `--tool` 填你自己的名字（workbuddy / trae / cursor / claude / codex / opencode），决定分片
- `--type` 取 `event`（默认）/ `decision` / `entity` / `belief` / `metric` / `artifact`
- `--topic` 逗号分隔，用于主题反链
- 长文本走管道：`... | node {{KERNEL}}/scripts/capture.mjs - --tool cursor`
- `--priv secret` 直写 `secret/`（不进 git、不进索引、不进日报），其它目录只留指针

它会算 id、日期、分片文件（`inbox/YYYY-MM.<tool>.md`）并重建索引。**不要手写 front matter 往 inbox 里塞**——
分片按工具隔离，就是为了多个工具同时写不撞车。

写完回一句「已归档 N 条」，不要背全文。

## 3. 硬规则（违反就停）

1. **不写 `kernel/ templates/ examples/`**——那是指向内核仓库的目录链接，改它等于改公开仓库。
2. **语料永不进公开仓库**；远端只能是私有语料库。
3. 不写密码、令牌、连接串到任何文件。
4. 只追加，不改、不删 `inbox/` 历史块；要更正用新记录 + `supersede:`。
5. 抓不到的数就不写，绝不编。
6. 涉及身体指标、用药、投资、法律的结论，只给框架 + 标出需要本人确认的部分。

## 4. 什么时候必须写回

一次工作里出现下面任何一种，结束前必须落库，否则等于没发生：

- 定下了一个方案、取舍、边界（→ `decision`）
- 跑通了一条可复用的流程（→ `artifact`，写清输入、步骤、验收）
- 发现了用户自己的偏好或纠正（→ `event`，topic 带 `preference`）
- 产生了可交付文件（→ `artifact`，正文写绝对路径）

## 5. 交接物是文件，不是聊天记录

给下一个工具留信息，只写三样：文件绝对路径、`projectId`/`nodeId` 这类外部 ID、验收结论。
别让下一个工具去翻上一个工具的对话。

## 6. 交活前跑一次体检

```bash
node {{KERNEL}}/scripts/check.mjs
```

`FAIL`（断链、重复 id、secret 越界、缺 falsifier）必须修完再说"做完了"；`WARN` 只说一句，不拦人。
', '949233011b0d1c21', now(), 'public');
insert into mem.preset_registry (key, kind, ref, group_name, note, updated_at) values ('preset:presets/skill/adapters/SKILL.md.tmpl', 'doc', 'presets/skill/adapters/SKILL.md.tmpl', 'skill', 'seed', now());
insert into mem.doc (path, kind, title, body, hash, updated_at, visibility) values ('presets/template/templates/artifact.md', 'preset', 'artifact.md', '---
id: art-{{NNN}}
type: artifact
date: {{YYYY-MM-DD}}
topic: []
priv: private
name: {{产出名}}
kind: article              # article|code|video|talk|tool|overturned-belief
url: ""                    # 或本地路径
published: {{YYYY-MM-DD}}
based_on: []               # ["[[bel-023]]"] 从哪条认知长出来的
outcome: {views: 0, feedback: ""}
---

## 一句话
{{这个产出解决了谁的什么问题}}

## 复盘（发布后补）
{{有效/无效；下次怎么改}}
', 'bb6d0e6c9340b2bc', now(), 'public');
insert into mem.preset_registry (key, kind, ref, group_name, note, updated_at) values ('preset:presets/template/templates/artifact.md', 'doc', 'presets/template/templates/artifact.md', 'template', 'seed', now());
insert into mem.doc (path, kind, title, body, hash, updated_at, visibility) values ('presets/template/templates/belief.md', 'preset', 'belief.md', '---
id: bel-{{NNN}}
type: belief
date: {{YYYY-MM-DD}}
topic: []
priv: private
claim: {{一句话陈述，必须可判断真假}}
kind: hypothesis            # observation|preference|hypothesis
evidence: B                 # A实测/原件 B自述记录 C记忆或AI推断
sources: []                 # ["[[20261011-e12]]"]
confidence: 0.5
falsifier: {{什么证据出现我会改}}     # 必填；没有推翻条件就不是信念
last_tested: {{YYYY-MM-DD}}
status: held                # held|challenged|overturned|retired
---

## 支撑
{{带 id 与等级的证据，逐条}}

## 反例与张力
{{与自己其他记录冲突的地方}}

<!-- 借来的框架不写在这里：用 refs: ["pack:<slug>"] 关联，行为被反复验证后才能升为 belief -->
', 'ae6c3c5b563b10d3', now(), 'public');
insert into mem.preset_registry (key, kind, ref, group_name, note, updated_at) values ('preset:presets/template/templates/belief.md', 'doc', 'presets/template/templates/belief.md', 'template', 'seed', now());
insert into mem.doc (path, kind, title, body, hash, updated_at, visibility) values ('presets/template/templates/decision.md', 'preset', 'decision.md', '---
id: {{YYYYMMDD-slug}}
type: decision
date: {{YYYY-MM-DD}}
topic: []
priv: private
question: {{一句话：要决定什么}}
reversibility: two-way      # one-way|two-way|unverified（不确定按 one-way 处理）
confidence: 0.0
status: pending             # pending|decided|blocked-on-precondition|done|overturned
sources_opened: 0           # 独立信息源数，默认要求 >=3
samples: 0                  # 实际样本量（看了几套/聊了几人）
packs_consulted: []         # ["pack:munger@0.1.0"]
worst_case: {{最坏结果}}
tolerable: false
cost_of_not: {{选这个意味着放弃什么}}
review_on: {{YYYY-MM-DD}}   # 到期进入月度审计
refs: []                    # ["[[20261011-e12]]", "pack:munger@0.1.0"]
---

## 可控变量三栏
- 100% 可控：
- 可影响：
- 只能承受：{{如实写，不要因为不可控就省略}}

## 探图状态
{{已看过的信息源与样本；未达标则结论只能是"暂缓 + 本周把图开大的三件事"}}

## 预演失败
{{假设 12 个月后这个决定被证明是错的，最可能的三个原因}}

## 执行前提检查
{{睡眠/身体、现金流缓冲、注意力余量。任一不足 → status: blocked-on-precondition}}

## 分歧表（装了多个包时才填）
| 包 | 结论 | 关键理由 |
|---|---|---|

## 结论与单一动作
{{决定}}
next_action: {{动作}} by {{日期}} check: {{可观测指标}}
', '880924e6a5db4a63', now(), 'public');
insert into mem.preset_registry (key, kind, ref, group_name, note, updated_at) values ('preset:presets/template/templates/decision.md', 'doc', 'presets/template/templates/decision.md', 'template', 'seed', now());
insert into mem.doc (path, kind, title, body, hash, updated_at, visibility) values ('presets/template/templates/entity.md', 'preset', 'entity.md', '---
id: ent-{{slug}}
type: entity
kind: person                # person|org|project|asset|place
name: {{显示名}}
topic: []
priv: private               # 可识别的第三方身份/敏感诊断默认 secret（内容只写在 secret/ 下）
created: {{YYYY-MM-DD}}
updated: {{YYYY-MM-DD}}
refs: []
---

## 事实
{{带日期与证据等级：- 2026-10-11 说了 X（A：聊天记录 attachments/…）}}

## 我的判断（inferred）
{{允许被推翻；标注是哪次复盘写的}}

## 交互记录（倒序追加）
- {{YYYY-MM-DD}} {{一事一行，含 id 指向 inbox 块}}
', '11c9955bd3e6e929', now(), 'public');
insert into mem.preset_registry (key, kind, ref, group_name, note, updated_at) values ('preset:presets/template/templates/entity.md', 'doc', 'presets/template/templates/entity.md', 'template', 'seed', now());
insert into mem.doc (path, kind, title, body, hash, updated_at, visibility) values ('presets/template/templates/inbox.md', 'preset', 'inbox.md', '---
id: {{YYYYMMDD-eNN}}
type: event
date: {{YYYY-MM-DD}}
slot: free            # changed|decided|misjudged|avoided|body|learned|next|free
topic: []
priv: private         # secret 内容不进日报/索引/git
refs: []
source: voice|text|screenshot|import
---

{{原话优先，一到五行，不修辞}}

<!-- 有原件时：file: attachments/{{YYYY}}/{{name}}.jpg ；摘要一行即可 -->
<!-- 数字同时落 metrics/<name>.md，这里只留一句 -->
', '2001aa628d647185', now(), 'public');
insert into mem.preset_registry (key, kind, ref, group_name, note, updated_at) values ('preset:presets/template/templates/inbox.md', 'doc', 'presets/template/templates/inbox.md', 'template', 'seed', now());
insert into mem.doc (path, kind, title, body, hash, updated_at, visibility) values ('presets/template/templates/metric.md', 'preset', '{{指标名，如 body-fat}}', '---
id: met-{{name}}
type: metric
date: {{YYYY-MM-DD}}          # 台账建立日，不是观测日
topic: []
priv: private                 # 健康/财务类原件不在库时降为 secret
unit: {{percent|kcal|hours|CNY}}
source: {{原件路径或采集方式}}
verified: {{true|false}}      # 原件不在库里时必须是 false
missing_policy: 留空不补零，不伪造
---

# {{指标名，如 body-fat}}

- {{YYYY-MM-DD}} {{值}}
- {{YYYY-MM-DD}} {{值}}

<!-- 一行一观测。宽表会让 grep 失效、让补录变痛苦。
     需要结构化时由外部脚本重建 index/，索引文件不写回语料。
     Metric 台账豁免 Event/Decision 的字段要求：无 confidence、无 review_on。 -->
', 'f74c64ea4a71dbad', now(), 'public');
insert into mem.preset_registry (key, kind, ref, group_name, note, updated_at) values ('preset:presets/template/templates/metric.md', 'doc', 'presets/template/templates/metric.md', 'template', 'seed', now());
insert into mem.doc (path, kind, title, body, hash, updated_at, visibility) values ('presets/template/templates/review-month.md', 'preset', 'review-month.md', '---
id: rev-m-{{YYYY}}-{{MM}}
type: review
period: monthly
derived: true
generated: {{YYYY-MM-DD}}
inputs: [{{4 份周报 id}}, {{到期决策 id}}]
---

## 1. 决策台账（到期项）
| id | 当时结论 | confidence | outcome | status |
|---|---|---|---|---|

## 2. 被推翻的信念清单（本节必须存在，空则写"本月无"）
- {{claim}} — confidence {{0.6 → 0.15}} — 触发证据 [[id]] — `status: overturned`
  <!-- 被推翻计为产出，写进 artifacts/ -->

## 3. 新假设（待用户确认后入 beliefs/）
- {{可证伪的陈述}} + falsifier

## 4. 数字面板（趋势描述，不做因果断言，标 inferred）

## 5. 下月一项重点

next_action: {{单一动作}} by {{YYYY-MM-DD}} check: {{可观测指标}}
', '2cda08e594527a81', now(), 'public');
insert into mem.preset_registry (key, kind, ref, group_name, note, updated_at) values ('preset:presets/template/templates/review-month.md', 'doc', 'presets/template/templates/review-month.md', 'template', 'seed', now());
insert into mem.doc (path, kind, title, body, hash, updated_at, visibility) values ('presets/template/templates/review-week.md', 'preset', 'review-week.md', '---
id: rev-w-{{YYYY}}-W{{ww}}
type: review
period: weekly
derived: true          # 派生物：可删除重建，不得被 refs 指向
generated: {{YYYY-MM-DD}}
inputs: [{{inbox 块 id 范围}}]
---

## 模式（重复 ≥2 次；每条必须回指至少 2 个 id）
- {{模式}} — 证据：[[id]]、[[id]] — 等级：A/B

## 偏差（说的与做的不一致）

## 被削弱 / 被验证的判断

## 未处理（我回避了什么，具体条目）

## 待补（缺关键字段的决策）

next_action: {{单一动作}} by {{YYYY-MM-DD}} check: {{可观测指标}}

<!-- 上限 40 行。超了说明在写作文，不是在蒸馏 -->
', '63033ad9ffc6413c', now(), 'public');
insert into mem.preset_registry (key, kind, ref, group_name, note, updated_at) values ('preset:presets/template/templates/review-week.md', 'doc', 'presets/template/templates/review-week.md', 'template', 'seed', now());

-- ── migrations/2026-12-02-role-layering.sql（t-20261202-33f670，同步：54432b 补救③）──
-- 2026-12-02 角色体系分层 v1：ai_roster=工具层（通道），mem.post=职能岗位层（角色）。
alter table mem.ai_roster add column if not exists kind text not null default 'tool';
update mem.ai_roster set kind='tool' where kind is distinct from 'tool';

create table if not exists mem.post (
    id                text primary key,
    user_id          text not null default 'owner',
    name             text not null,
    duties           text not null default '',
    rules_refs       jsonb not null default '[]'::jsonb,
    context_pack_path text not null default '',
    handover_doc_path text not null default '',
    bound_tool       text not null default '',
    role             text not null default 'worker',
    preferred_order  integer not null default 100,
    enabled          boolean not null default true,
    migrated_from    text not null default '',
    updated_at       timestamptz not null default now(),
    unique (user_id, name)
);
alter table mem.post add constraint post_role_ck check (role in ('arbiter','worker'));
create index if not exists idx_post_bound on mem.post (user_id, bound_tool);

insert into mem.post (id, name, duties, rules_refs, context_pack_path, bound_tool, role, migrated_from)
values ('post:review-auditor', '复盘·审计专家',
'独立验收（执行者不得自验自结，rule 9796ccfe）
状态治理审计（state 与 brief.state 一致、无隐形状态、run_log 留痕）
认领与超时事件复盘（读 mem.collab_event，核 claim 冲突/超时未改派/attempt 超限）
验收抽样：P0 全验，P1 每批 ≥30% 且不少于 3 张；涉及删除/改库/发消息一律全验
规则层健康（approved/visible/hidden、mandatory 注入数、悬挂条目）',
'[{"note": "验收独立", "path": "cloud/owner/20261202-9796ccfe.md"}, {"note": "职责边界", "path": "cloud/owner/20261202-0ea2fb7d.md"}, {"note": "做事顺序", "path": "cloud/owner/20261202-f65d0bdf.md"}]'::jsonb,
'cloud/owner/20261202-9796ccfe.md', 'opencode', 'worker', 'ai_roster:auditor')
on conflict (id) do nothing;

update mem.ai_roster set kind='tool', meta=coalesce(meta,'{}'::jsonb)||'{"migrated_to":"post:review-auditor"}'::jsonb
 where id='auditor';

insert into mem.post (id, name, duties, rules_refs, bound_tool, role, preferred_order) values
('post:president', '总裁',
'理解需求→拆解任务→派单→验收；不下场执行（总监不下场）
任务卡五要素交底（background/constraints/do/dont/acceptance）
验收独立：执行者不得自验自结（rule 9796ccfe）
待决事项只列不决，不代用户拍板',
'[{"note": "职责边界", "path": "cloud/owner/20261202-0ea2fb7d.md"}, {"note": "任务卡格式", "path": "cloud/owner/20261202-9de436bf.md"}, {"note": "验收独立", "path": "cloud/owner/20261202-9796ccfe.md"}, {"note": "做事顺序", "path": "cloud/owner/20261202-f65d0bdf.md"}]'::jsonb,
'catpaw', 'arbiter', 10),
('post:java-backend', 'Java·后端',
'后端接口/数据层开发：API 实现、SQL 与索引优化、部署脚本
按任务卡 brief 交付，产物附文件:行号证据
遵守部署红线（fail 不是 warn、不绕过 precheck）', '[]'::jsonb,
'workbuddy', 'worker', 30),
('post:frontend', '前端', '面板/页面开发与构建：React 组件、dist 构建、浏览器实测口径', '[]'::jsonb,
'catpaw', 'worker', 40),
('post:tester', '测试', '用例执行（P0 全验/P1≥30%）、测试报告写入 mem.test_report、避坑记录', '[]'::jsonb,
'opencode', 'worker', 50)
on conflict (id) do nothing;

-- ── migrations/2026-12-02-want-post.sql（t-20261202-54432b）──
-- 2026-12-02 want_post × want_ai 双轨：任务卡表达「以什么身份干」(want_post=mem.post.id)
-- 与「用什么工具干」(want_ai=ai_roster.id)；dispatch 解析 want_post→bound_tool→回退 want_ai。
alter table mem.collab_task add column if not exists want_post text not null default '';
comment on column mem.collab_task.want_post is '指定承接职能角色（mem.post.id，如 post:java-backend）；空=按 want_ai/能力自动派单';


-- ── migrations/2026-12-02-fly-telemetry.sql（t-20261202-f1701c 上下文遥测 v1）──
-- 每轮 gate 收口一行（订阅点 app/service.py::_gate_log 尾部），只读观测、零干预。

create table if not exists mem.fly_ctx_turn (
  id                   bigserial primary key,
  user_id              text        not null default 'owner',
  source               text        not null default 'gate',   -- gate 入口来源（gate/fast/search…）
  conversation_id      text        not null default '',       -- 会话锚（空=无会话，不做压缩观测）
  turn                 int,                                    -- 轮次号（fast 路径宿主不传，可空）
  prompt_chars         int         not null default 0,        -- 本轮输入字符数（清洗后；token 字符代理）
  injected_chars       int         not null default 0,        -- 注入上下文字符数（水位代理，同 gate_log）
  hit_count            int         not null default 0,        -- 注入条数（同 gate_log.count 口径）
  compress_ratio       numeric(10,3),                          -- 注入/输入比 = injected/prompt
  peak_prompt_chars    int         not null default 0,        -- 会话内此前 prompt 峰值（压缩基线）
  compaction_suspected boolean     not null default false,    -- prompt 腰斩于峰值(≥300字) → 疑似压缩；v1 启发式，短轮次（如「继续」）有误报可能，只观测不干预
  compression_ratio    numeric(10,3),                          -- 疑似压缩时 压后/峰前
  latency_ms           int         not null default 0,
  stage_ms             jsonb,                                  -- 阶段耗时（同 gate_log.stage_ms）
  recall_mode          text        not null default '',
  slow                 boolean     not null default false,
  ok                   boolean     not null default true,
  error                text        not null default '',
  gate_log_id          bigint,                                 -- 关联 mem.gate_log.id
  created_at           timestamptz not null default now()
);

create index if not exists idx_fly_ctx_turn_conv
  on mem.fly_ctx_turn (user_id, conversation_id, created_at desc);
create index if not exists idx_fly_ctx_turn_time
  on mem.fly_ctx_turn (created_at desc);

-- ── 近 20 轮窗口视图：水位 / 压缩比 / 耗时（按会话聚合，供水位/压缩比指标使用）──
create or replace view mem.fly_ctx_window as
with ranked as (
  select t.*,
         row_number() over (partition by user_id, conversation_id
                            order by created_at desc) as rn
  from mem.fly_ctx_turn t
)
select user_id,
       conversation_id,
       count(*)                                            as turns,
       round(avg(prompt_chars))::int                       as avg_prompt_chars,
       max(prompt_chars)                                   as peak_prompt_chars,
       round(avg(injected_chars))::int                     as avg_injected_chars,
       max(injected_chars)                                 as peak_injected_chars,
       round(avg(compress_ratio), 3)                       as avg_compress_ratio,
       count(*) filter (where compaction_suspected)        as compactions,
       min(compression_ratio)                              as deepest_compression,
       round(avg(latency_ms))::int                         as avg_latency_ms,
       max(latency_ms)                                     as peak_latency_ms,
       count(*) filter (where slow)                        as slow_calls,
       count(*) filter (where not ok)                      as failed_calls,
       max(created_at)                                     as last_turn_at
from ranked
where rn <= 20 and conversation_id <> ''
group by user_id, conversation_id;

-- 查询口径备忘：
-- ① 会话水位趋势（逐轮）：
--    select turn, prompt_chars, injected_chars, compress_ratio, created_at
--      from mem.fly_ctx_turn where conversation_id='<会话id>' order by created_at;
-- ② 压缩事件：
--    select conversation_id, prompt_chars, peak_prompt_chars, compression_ratio, created_at
--      from mem.fly_ctx_turn where compaction_suspected order by created_at desc;
-- ③ 近 20 轮均值/峰值：select * from mem.fly_ctx_window order by last_turn_at desc;

-- ── migrations/2026-12-02-ca3471-doc-versioning.sql（t-20261202-ca3471 /ai/doc 文档版本化）──
-- mem.doc 三列已在上面建表段内联；这里补链查询索引与存量回填（幂等可重跑）。
create index if not exists doc_user_dockey_idx on mem.doc (user_id, doc_key, updated_at);
with ranked as (
    select path,
           row_number() over (partition by user_id, lower(trim(coalesce(title, ''))) order by updated_at, path) as rn,
           lag(path)    over (partition by user_id, lower(trim(coalesce(title, ''))) order by updated_at, path) as prev_path
    from mem.doc
)
update mem.doc d
   set doc_key  = case when coalesce(trim(d.title), '') = '' then d.path
                       else lower(trim(d.title)) end,
       version  = r.rn,
       prev_id  = coalesce(r.prev_path, '')
  from ranked r
 where d.path = r.path;
-- 口径注释：doc_key=lower(trim(title))（topic_key 口径，与 doc_current 视图同源）；空标题回落 path。
-- 新文档写回时维护三列属阶段二（编辑/发布写回），阶段一只读展示。

-- t-20261202-0311d5：记忆队列 daemon——断档告警表（幂等可重跑）。
-- 不改 mem.queue_item 结构；消化事件复用 mem.collab_event(type='note', task_id='queue-daemon')。
CREATE TABLE IF NOT EXISTS mem.queue_alert (
    id               bigint generated always as identity primary key,
    user_id          text    not null default 'owner',
    kind             text    not null default 'stall',
    pending_count    int     not null default 0,
    hours_since_last numeric not null default 0,
    detail           text    not null default '',
    raised_at        timestamptz not null default now(),
    resolved_at      timestamptz,
    resolved_note    text    not null default '',
    constraint queue_alert_kind_ck check (kind in ('stall'))
);
COMMENT ON TABLE mem.queue_alert IS '队列消化断档告警（t-20261202-0311d5）：同类 open 告警去重，恢复消化自动 resolve';
CREATE INDEX IF NOT EXISTS queue_alert_open_idx
    ON mem.queue_alert (user_id, kind) WHERE resolved_at IS NULL;

-- ── migrations/2026-12-07-work-mode.sql（t-20261207-63bca4 自由模式/决策模式单一真源）──
-- 复用 mem.item_state(subject_type='work_mode', subject_id='owner')，不新建表；只补到期列。
alter table mem.item_state add column if not exists until_at timestamptz;
comment on column mem.item_state.until_at is
  '到期时间（work_mode 用）：until_at 到期后读路径自动回落 decision 并注明；其余 subject_type 不写此列';

-- ── migrations/2026-12-05-agent-job.sql + 2026-12-05-agent-job-source-text.sql + 2026-12-07-live-table-recipe-job.sql（活表 R1 t-20261207-1481f3）──
-- 活表：agent_job 事件驱动任务表（本 base 快照早期未收录，此处补齐以含 R1 归属/产物列）
CREATE TABLE IF NOT EXISTS mem.agent_job (
    id          text primary key,
    user_id     text not null,
    source_type text not null,
    source_id   text not null,
    kind        text not null default 'queue_item',
    state       text not null default 'pending',
    priority    integer not null default 2,
    plan        jsonb not null default '{}'::jsonb,
    plan_hash   text not null default '',
    source_hash text not null default '',
    confidence  numeric,
    tokens      integer not null default 0,
    cost        numeric not null default 0,
    attempts    integer not null default 0,
    evidence    jsonb not null default '[]'::jsonb,
    fail_code   text not null default '',
    fail_msg    text not null default '',
    claimed_at  timestamptz,
    started_at  timestamptz,
    finished_at timestamptz,
    created_at  timestamptz not null default now(),
    updated_at  timestamptz not null default now(),
    source_text text not null default '',
    -- 活表 R1：归属 recipe 与产物指针
    recipe_key text,
    batch_id   text,
    model      text,
    output_ref text,
    progress   jsonb not null default '{}'::jsonb
);
alter table mem.agent_job drop constraint if exists agent_job_state_ck;
alter table mem.agent_job add constraint agent_job_state_ck
    check (state in ('pending', 'running', 'review', 'done', 'failed'));
create unique index if not exists agent_job_dedup_idx
    on mem.agent_job (user_id, source_type, source_id, plan_hash);
do $$
begin
  if not exists (
    select 1 from pg_constraint
    where conname = 'agent_job_recipe_dedup_uniq'
      and conrelid = 'mem.agent_job'::regclass
  ) then
    alter table mem.agent_job
      add constraint agent_job_recipe_dedup_uniq
      unique (source_type, source_id, recipe_key, source_hash);
  end if;
end $$;
create index if not exists agent_job_state_idx on mem.agent_job (user_id, state, priority, created_at);
create index if not exists agent_job_state_priority_idx on mem.agent_job (state, priority);
create index if not exists agent_job_recipe_state_idx   on mem.agent_job (recipe_key, state);
create index if not exists agent_job_claimed_at_idx     on mem.agent_job (claimed_at);
comment on table mem.agent_job is 'Agentic 管线任务表：事件触发→planner→executor→guard 的状态机';

-- init.sql 结束

