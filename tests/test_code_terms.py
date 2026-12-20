from vec2context.retrieval import search_terms as terms


def test_camel_and_acronym_identifiers_expand_without_losing_original(monkeypatch):
    monkeypatch.setenv("VEC_CODE_TERMS", "1")
    assert "refreshtokenhandler" in terms("refreshTokenHandler")
    assert {"refresh", "token", "handler"} <= set(terms("refreshTokenHandler"))
    assert {"http", "server", "config"} <= set(terms("HTTPServerConfig"))
    assert {"get", "user", "id"} <= set(terms("get_user_id"))


def test_spanish_accents_and_stopwords_preserved():
    assert terms("Configuración de autenticación en el servidor") == [
        "configuracion", "autenticacion", "servidor"
    ]


def test_toggle_rebuilds_existing_index_without_changing_markdown(tmp_path, monkeypatch):
    from vec2context import call
    from vec2context.store import Vault

    monkeypatch.setenv("VEC_HOME", str(tmp_path / "vault"))
    monkeypatch.setenv("VEC_PROJECT", "identifier-fixture")
    monkeypatch.delenv("VEC_E5_DIR", raising=False)
    monkeypatch.setenv("VEC_INDEX_MANIFEST", "1")
    row = call("memory_store", dict(title="Module", content="Implement refreshTokenHandler.",
                                    source="fixture", evidence=["test"]))["items"][0]
    path = Vault().root / (row["id"] + ".md")
    original = path.read_bytes()
    for enabled in (False, True, False):
        monkeypatch.setenv("VEC_CODE_TERMS", str(int(enabled)))
        with Vault().open() as v:
            assert bool(v.index.search("handler", mode="B")) == enabled
            assert v.index.search("refreshTokenHandler", mode="B")[0]["id"] == row["id"]
        assert path.read_bytes() == original


def test_unicode_and_path_components(monkeypatch):
    monkeypatch.setenv("VEC_CODE_TERMS", "1")
    assert terms("configuracio\u0301n") == terms("configuración")
    assert {"http", "server", "config", "path"} <= set(terms("src/HTTPServer::config_path.py"))
