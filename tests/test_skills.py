import pytest

from sim_gui.services.skills import skill_metadata
from sim_gui.services.settings import Settings


@pytest.mark.parametrize("scalar,expected", [
    ('>-\n    Первая строка\n    вторая строка', 'Первая строка вторая строка'),
    ('>\n    First\n    second', 'First second\n'),
    ('|-\n    First\n    second', 'First\nsecond'),
    ('|\n    First\n    second', 'First\nsecond\n'),
    ('"Quoted: description"', 'Quoted: description'),
])
def test_frontmatter_descriptions(scalar, expected):
    text = f'\ufeff---\r\nname: fixture\r\ndescription: {scalar}\n---\n# Instructions\n'
    assert skill_metadata(text)['description'] == expected


def test_catalog_reads_whole_description_and_ignores_body(tmp_path, monkeypatch):
    engine = tmp_path / 'engine'
    skill = engine / 'skills' / 'fixture' / 'SKILL.md'
    skill.parent.mkdir(parents=True)
    skill.write_text('---\nname: fixture\ndescription: >-\n    First line\n    second line\n---\ndescription: body text\n', encoding='utf-8')
    monkeypatch.setattr('sim_gui.services.settings.Path.home', lambda: tmp_path / 'home')
    settings = Settings(tmp_path / 'data')
    settings.values['engine_path'] = str(engine)
    assert settings.catalog()['skills'][0]['description'] == 'First line second line'
    assert skill_metadata('# Body\ndescription: not metadata') == {}


def test_malformed_other_field_keeps_folded_description():
    text = '---\nname: invalid: yaml\ndescription: >-\n    Still readable\n    across lines\n---\n'
    assert skill_metadata(text)['description'] == 'Still readable across lines'
