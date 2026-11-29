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
SELECT pg_catalog.set_config('search_path', '', false);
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
    created_at timestamp with time zone DEFAULT now() NOT NULL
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
--

