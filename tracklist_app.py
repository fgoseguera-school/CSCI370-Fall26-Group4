"""
Tracklist: A Music Database - Phase 5 Application Interface
Streamlit + psycopg2 + PostgreSQL

Run:  streamlit run tracklist_app.py
Needs: pip install streamlit psycopg2-binary pandas
Assumes the schemas/tables/views from earlier phases:
  spotify.track(track_id PK, track_name, track_artist FK, track_popularity,
                track_album_id FK, playlist_id FK, ...)
  spotify.artist(track_artist PK, ...)
  spotify.playlist(playlist_id PK, playlist_name, playlist_genre, playlist_subgenre)
  public.v_genre_leaderboard (view from Phase 4, #7)
"""
import secrets
from contextlib import closing

import pandas as pd
import psycopg2
import streamlit as st

st.set_page_config(page_title="Tracklist", page_icon="🎵", layout="wide")
st.title("🎵 Tracklist: A Music Database")

# ---------------------------------------------------------------- connection
with st.sidebar:
    st.header("Database Connection")
    host = st.text_input("Host", "localhost")
    port = st.text_input("Port", "5432")
    dbname = st.text_input("Database", "course_db")
    username = st.text_input("Username", "course_user")
    password = st.text_input("Password", type="password")
    page = st.radio(
        "Go to",
        ["Genre Rankings", "Search Songs", "Playlists (CRUD)",
         "Add Track (RIC demo)", "Reports", "Test Log"],
    )


def get_conn():
    return psycopg2.connect(host=host, port=port, dbname=dbname,
                            user=username, password=password)


def run_select(sql, params=None):
    """SELECT -> DataFrame (parameterized, so no SQL injection)."""
    with closing(get_conn()) as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        cols = [c[0] for c in cur.description]
        return pd.DataFrame(cur.fetchall(), columns=cols)


def run_write(sql, params=None):
    """INSERT / UPDATE / DELETE -> number of rows affected (commits on success)."""
    with closing(get_conn()) as conn:
        try:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                n = cur.rowcount
            conn.commit()
            return n
        except Exception:
            conn.rollback()
            raise


def log_test(name, ok, detail=""):
    st.session_state.setdefault("tests", []).append(
        {"test": name, "result": "PASS" if ok else "FAIL", "detail": detail})


# ------------------------------------------------------------ 1. genre view
if page == "Genre Rankings":
    st.subheader("Genre popularity leaderboard")
    st.caption("Reads the layered view v_genre_leaderboard (Phase 4 #7).")
    if st.button("Show Genre Rankings"):
        try:
            df = run_select("""
                SELECT genre_rank, playlist_genre, playlist_entries, average_popularity
                FROM public.v_genre_leaderboard
                ORDER BY genre_rank;""")
            st.success("SQL query executed successfully!")
            st.dataframe(df, hide_index=True, use_container_width=True)
            st.bar_chart(df.set_index("playlist_genre")["average_popularity"])
            log_test("Genre leaderboard SELECT", len(df) > 0, f"{len(df)} genres")
        except Exception as e:
            st.error(f"Database connection or query failed: {e}")

# ----------------------------------------------------------- 2. search songs
elif page == "Search Songs":
    st.subheader("Search songs")
    c1, c2, c3 = st.columns([2, 1, 1])
    text = c1.text_input("Title or artist contains")
    try:
        genres = run_select(
            "SELECT DISTINCT playlist_genre FROM spotify.playlist ORDER BY 1"
        )["playlist_genre"].tolist()
    except Exception as e:
        genres = []
        st.error(f"Could not load genres: {e}")
    genre = c2.selectbox("Genre", ["All"] + genres)
    min_pop = c3.slider("Min popularity", 0, 100, 0)

    if st.button("Search"):
        sql = """
            SELECT t.track_name, t.track_artist, p.playlist_genre,
                   p.playlist_name, t.track_popularity
            FROM spotify.track t
            JOIN spotify.playlist p ON t.playlist_id = p.playlist_id
            WHERE (t.track_name ILIKE %s OR t.track_artist ILIKE %s)
              AND t.track_popularity >= %s
              AND (%s = 'All' OR p.playlist_genre = %s)
            ORDER BY t.track_popularity DESC
            LIMIT 200;"""
        like = f"%{text}%"
        try:
            df = run_select(sql, (like, like, min_pop, genre, genre))
            st.write(f"{len(df)} result(s) (max 200)")
            st.dataframe(df, hide_index=True, use_container_width=True)
            log_test("Search songs", True, f"text='{text}', genre={genre}, min={min_pop}")
        except Exception as e:
            st.error(f"Query failed: {e}")

# ------------------------------------------------------ 3. playlist CRUD
elif page == "Playlists (CRUD)":
    st.subheader("Manage playlists")
    tab_r, tab_c, tab_u, tab_d = st.tabs(["View", "Create", "Rename", "Delete"])

    with tab_r:  # READ
        q = st.text_input("Filter by name", key="pl_filter")
        try:
            df = run_select("""
                SELECT p.playlist_id, p.playlist_name, p.playlist_genre,
                       p.playlist_subgenre, COUNT(t.track_id) AS num_tracks
                FROM spotify.playlist p
                LEFT JOIN spotify.track t ON t.playlist_id = p.playlist_id
                WHERE p.playlist_name ILIKE %s
                GROUP BY p.playlist_id, p.playlist_name, p.playlist_genre, p.playlist_subgenre
                ORDER BY p.playlist_name
                LIMIT 200;""", (f"%{q}%",))
            st.dataframe(df, hide_index=True, use_container_width=True)
        except Exception as e:
            st.error(f"Query failed: {e}")

    with tab_c:  # INSERT
        with st.form("create_playlist"):
            name = st.text_input("Playlist name")
            g = st.text_input("Genre", "pop")
            sg = st.text_input("Subgenre", "dance pop")
            if st.form_submit_button("Create Playlist"):
                if not name.strip():
                    st.warning("Name is required.")
                else:
                    new_id = secrets.token_urlsafe(16)[:22]
                    try:
                        n = run_write("""
                            INSERT INTO spotify.playlist
                              (playlist_id, playlist_name, playlist_genre, playlist_subgenre)
                            VALUES (%s, %s, %s, %s);""", (new_id, name.strip(), g, sg))
                        st.success(f"Inserted {n} row. playlist_id = {new_id}")
                        log_test("INSERT playlist", n == 1, new_id)
                    except Exception as e:
                        st.error(f"Insert failed: {e}")
                        log_test("INSERT playlist", False, str(e))

    with tab_u:  # UPDATE
        try:
            pls = run_select("SELECT playlist_id, playlist_name FROM spotify.playlist "
                             "ORDER BY playlist_name LIMIT 500;")
        except Exception as e:
            pls = pd.DataFrame(columns=["playlist_id", "playlist_name"])
            st.error(f"Could not load playlists: {e}")
        if not pls.empty:
            labels = {f"{r.playlist_name} ({r.playlist_id})": r.playlist_id
                      for r in pls.itertuples()}
            choice = st.selectbox("Playlist", list(labels), key="upd_pick")
            new_name = st.text_input("New name", key="upd_name")
            if st.button("Update Name"):
                try:
                    n = run_write("UPDATE spotify.playlist SET playlist_name = %s "
                                  "WHERE playlist_id = %s;", (new_name, labels[choice]))
                    st.success(f"Updated {n} row.")
                    log_test("UPDATE playlist", n == 1, labels[choice])
                except Exception as e:
                    st.error(f"Update failed: {e}")

    with tab_d:  # DELETE (shows RIC protection)
        pid = st.text_input("playlist_id to delete")
        if st.button("Delete Playlist"):
            try:
                n = run_write("DELETE FROM spotify.playlist WHERE playlist_id = %s;", (pid,))
                if n:
                    st.success(f"Deleted {n} row.")
                else:
                    st.warning("No playlist with that id.")
                log_test("DELETE playlist", n == 1, pid)
            except psycopg2.errors.ForeignKeyViolation as e:
                st.error("Blocked by referential integrity: tracks still reference this "
                         "playlist. Reassign or delete those tracks first.")
                st.code(str(e))
                log_test("DELETE playlist w/ children rejected (RIC)", True, pid)
            except Exception as e:
                st.error(f"Delete failed: {e}")

# ---------------------------------------------------- 4. add track (RIC demo)
elif page == "Add Track (RIC demo)":
    st.subheader("Add a track to a playlist")
    st.caption("Inserts into spotify.track. Bad foreign keys are rejected by PostgreSQL.")
    with st.form("add_track"):
        tid = st.text_input("track_id (22 chars)", secrets.token_urlsafe(16)[:22])
        tname = st.text_input("Track name")
        tartist = st.text_input("Artist (must already exist in spotify.artist)")
        pop = st.number_input("Popularity", 0, 100, 50)
        pid = st.text_input("playlist_id (must exist)")
        if st.form_submit_button("Add Track"):
            try:
                n = run_write("""
                    INSERT INTO spotify.track
                      (track_id, track_name, track_artist, track_popularity, playlist_id)
                    VALUES (%s, %s, %s, %s, %s);""", (tid, tname, tartist, pop, pid))
                st.success(f"Inserted {n} row.")
                log_test("INSERT track (valid FKs)", n == 1, tid)
            except psycopg2.errors.ForeignKeyViolation as e:
                st.error("Rejected: artist or playlist does not exist (referential integrity).")
                st.code(str(e))
                log_test("INSERT track (bad FK rejected)", True, tid)
            except Exception as e:
                st.error(f"Insert failed: {e}")

# --------------------------------------------------------------- 5. reports
elif page == "Reports":
    st.subheader("Reports")
    report = st.selectbox("Report", [
        "Top 10 tracks by popularity",
        "Top artists by total popularity",
        "Tracks per genre",
    ])
    queries = {
        "Top 10 tracks by popularity": """
            SELECT track_name, track_artist, track_popularity
            FROM spotify.track ORDER BY track_popularity DESC LIMIT 10;""",
        "Top artists by total popularity": """
            SELECT track_artist, COUNT(*) AS num_tracks,
                   SUM(track_popularity) AS total_popularity,
                   ROUND(AVG(track_popularity)::numeric, 1) AS avg_popularity
            FROM spotify.track GROUP BY track_artist
            ORDER BY total_popularity DESC LIMIT 10;""",
        "Tracks per genre": """
            SELECT p.playlist_genre, COUNT(*) AS num_tracks
            FROM spotify.track t JOIN spotify.playlist p ON t.playlist_id = p.playlist_id
            GROUP BY p.playlist_genre ORDER BY num_tracks DESC;""",
    }
    if st.button("Generate Report"):
        try:
            df = run_select(queries[report])
            st.dataframe(df, hide_index=True, use_container_width=True)
            num = df.select_dtypes("number").columns
            if len(num) and len(df) > 1:
                st.bar_chart(df.set_index(df.columns[0])[num[-1]])
            log_test(f"Report: {report}", len(df) > 0, f"{len(df)} rows")
        except Exception as e:
            st.error(f"Report failed: {e}")

# ------------------------------------------------------------- 6. test log
else:
    st.subheader("Test log (this session)")
    tests = st.session_state.get("tests", [])
    if tests:
        st.dataframe(pd.DataFrame(tests), hide_index=True, use_container_width=True)
    else:
        st.info("Run actions on the other pages; each is recorded here for your demo.")
