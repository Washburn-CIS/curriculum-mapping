import inspect
from .curriculumlib import *
import os
from os import listdir

def test_all_topic_references_are_valid():
    for ay in available_years():
        for syllabus in load_syllabi(ay):
            topics = []
            topics.extend(syllabus.topics)
            while topics:
                topic = topics.pop()
                for coverage in topic.coverages:
                    try:
                        standard = load_standard(coverage['standard'])
                        assert isinstance(standard, Standard)
                        topic = standard.topic_coverage_lookup(coverage)
                        assert isinstance(topic, Topic)
                    except:
                        assert False, 'error in ' + ay + ' ' + syllabus.subject + str(syllabus.number) + ' topic ' + str(topic.id)

                topics.extend(topic.subtopics)

def test_all_outcome_references_are_valid():
    for ay in available_years():
        for syllabus in load_syllabi(ay):
            for objective in syllabus.objectives:
                for coverage in objective.coverages:
                    try:
                        standard = load_standard(coverage['standard'])
                        assert isinstance(standard, Standard)
                        outcome = standard.outcome_coverage_lookup(coverage)
                        assert isinstance(outcome, Outcome)
                    except:
                        assert False, 'error in ' + ay + ' ' + syllabus.subject + str(syllabus.number) + ' objective ' + str(objective.id)


########################################################################
# Test Standards
########################################################################

def test_parse_standards():
  standards = load_standards()
  assert len(standards) > 0
  for standard in standards:
    assert isinstance(standard, str)
    assert isinstance(standards[standard], Standard)

def test_cs2017_standard_content():
    standards = load_standards()
    cs2017 = standards['acm-cs2013']
    assert cs2017
    assert cs2017.name == 'Computer Science Curricula'
    assert cs2017.body == 'acm/ieee'
    assert cs2017.version == '2013'
    assert cs2017.kas
    assert cs2017.kas['SE']
    sp = cs2017.kas['SE']
    assert sp.name == 'Software Engineering'
    assert sp.kas['SVAV']
    svav = sp.kas['SVAV']
    assert svav.name == 'Software Verification and Validation'
    assert len(svav.topics) == 17
    assert len(svav.outcomes) == 17
    topic = svav.topics[1]
    assert topic.text.strip() == 'Inspections, reviews, audits'
    assert topic.importance == 'tier2'
    outcome = svav.outcomes[0]
    assert outcome.text.strip() == 'Distinguish between program validation and verification.'
    assert outcome.importance == 'tier2'
    assert outcome.mastery_level == 'familiarity'

# a course covering CS2013 SE/SVAV outcome 1 and topic 2 (the Washburn course files have no coverages yet)
FIXTURE = """<?xml version="1.0" encoding="UTF-8"?>
<course xmlns="https://csmp.missouriwestern.edu" startYear="2025-2026">
  <college>CAS</college>
  <subject>CM</subject>
  <number>999</number>
  <title>Fixture</title>
  <offered>fall</offered>
  <scheduleType>lecture</scheduleType>
  <catalogDescription>Test fixture.</catalogDescription>
  <prerequisites/>
  <objectives>
    <objective>Distinguish validation from verification.<covers standard="acm-cs2013" knowledgeArea="SE/SVAV" id="1"/></objective>
  </objectives>
  <outline>
    <topic>Verification<topic>Inspections<covers standard="acm-cs2013" knowledgeArea="SE/SVAV" id="2"/></topic></topic>
  </outline>
</course>
"""

def fixture_syllabus():
    import tempfile
    with tempfile.NamedTemporaryFile('w', suffix='.xml', delete=False) as f:
        f.write(FIXTURE)
    try:
        return Syllabus('2025-2026', f.name)
    finally:
        os.remove(f.name)

def test_outcome_coverage_list():
    syl = fixture_syllabus()
    assert syl.get_outcome_coverages()

def test_outcome_coverage_lookup():
    standards = load_standards()
    cs2013 = standards['acm-cs2013']
    syl = fixture_syllabus()
    outcome = syl.objectives[0]
    coverage = outcome.coverages[0]
    loutcome = cs2013.outcome_coverage_lookup(coverage)
    assert loutcome

def test_topic_coverage_lookup():
    standards = load_standards()
    cs2013 = standards['acm-cs2013']
    syl = fixture_syllabus()
    topic = syl.topics[0]
    subtopic = topic.subtopics[0]
    coverage = subtopic.coverages[0]
    ltopic = cs2013.topic_coverage_lookup(coverage)
    assert ltopic

def test_topic_coverage_lookup_direct():
    standards = load_standards()
    cs2017 = standards['acm-cs2013']
    ka = cs2017.kas['SDF']
    assert ka
    ska = ka.kas['AAD']
    assert ska
    topic = ska.topics[1]
    assert topic
   

def test_every_outcome_coverage():
    standards = load_standards()
    for ay in available_years():
        syllabi = load_syllabi(ay)
        for syllabus in syllabi:
            for outcome in syllabus.objectives:
                for coverage in outcome.coverages:
                    if coverage['standard'] in standards: # todo: change to assertion once all standards are in place
                      standard = standards[coverage['standard']]
                      assert coverage['id'].isdigit(), syllabus.subject + "-" + syllabus.number + " has bad coverage"
                      outcome = standard.outcome_coverage_lookup(coverage)
                      assert outcome is not None, str(coverage) + " outcome not found for" + syllabus.subject + syllabus.number


def test_every_topic_coverage():
    standards = load_standards()
    for ay in available_years():
        syllabi = load_syllabi(ay)
        for syllabus in syllabi:
            topics = syllabus.topics
            while topics:
                topic = topics[0]
                topics = topics[1:]
                if topic.subtopics:
                    topics.extend(topic.subtopics)
                for coverage in topic.coverages:
                    if coverage['standard'] in standards: # todo: change to assertion once all standards are in place
                      standard = standards[coverage['standard']]
                      topic = standard.topic_coverage_lookup(coverage)
                      assert topic is not None, str(coverage) + " topic not found for" + syllabus.subject + syllabus.number


def test_add_coverage():
    standards = load_standards()
    cs2013 = standards['acm-cs2013']
    assert cs2013.outcome_coverage() == 0
    assert cs2013.topic_coverage() == 0
    syl = fixture_syllabus()
    ka = cs2013.kas['SE']
    assert ka.outcome_coverage() == 0.0
    assert ka.topic_coverage() == 0.0

    # add the fixture's coverages and check coverage level
    cs2013.add_coverage(syl)
    # TODO: update later with specific number once coverages settle
    assert cs2013.outcome_coverage() > 0
    assert cs2013.topic_coverage() > 0
    assert ka.outcome_coverage() > 0
    assert ka.topic_coverage() > 0 



########################################################################
# Test Washburn courses and programs
########################################################################

def test_available_years():
    assert available_years() == ['2020-2021', '2021-2022', '2022-2023', '2023-2024', '2024-2025', '2025-2026']

def test_one_version_per_course_per_year():
    for ay in available_years():
        codes = [(s.subject, s.number) for s in load_syllabi(ay)]
        assert codes and len(codes) == len(set(codes)), ay

def test_course_versions():
    old = load_syllabus('2022-2023', 'CM', '101')
    new = load_syllabus('2023-2024', 'CM', '101')
    assert old.start_year == '2020-2021' and old.end_year == '2022-2023'
    assert new.start_year == '2023-2024'
    assert 'KSSR' in load_syllabus('2024-2025', 'CM', '101').attributes
    assert 'KSSR' not in old.attributes
    try:
        load_syllabus('2020-2021', 'AI', '108')  # first listed in 2025-2026
        assert False
    except LookupError:
        pass

def test_course_prerequisites():
    cm111 = load_syllabus('2020-2021', 'CM', '111')
    assert cm111.credit_hours == 4
    assert ('MA', '116') in cm111.prerequisite_courses
    assert cm111.prerequisites.startswith('MA 116 (C or better)')

def test_programs_and_components():
    programs = load_programs('2025-2026')
    assert {'CIS-BS', 'CIS-BA', 'CIS-AA', 'GENED', 'UNIV-BACHELOR', 'CAS-BS', 'AI-CERT'} <= set(programs)
    assert set(load_programs('2025-2026', type='component')) == \
        {'GENED', 'UNIV-BACHELOR', 'UNIV-ASSOCIATE', 'CAS-BA', 'CAS-BS', 'CAS-AA'}
    assert 'AI-CERT' not in load_programs('2024-2025')
    bs = programs['CIS-BS']
    assert bs.type == 'degree' and bs.degree == 'BS' and bs.college == 'CAS'
    assert {r.ref for r in bs.references()} == {'GENED', 'CAS-BS', 'UNIV-BACHELOR'}
    assert 0 < bs.min_hours() <= bs.max_hours()

def test_every_program_reference_resolves():
    for ay in available_years():
        for code, program in load_programs(ay).items():
            for ref in program.references():
                assert ref.target is not None, ay + ' ' + code + ' -> ' + ref.ref
            for rule in program.all_rules():
                if rule.kind == 'course' and rule.subject in ('AI', 'CM'):
                    assert rule.course is not None, ay + ' ' + code + ' ' + rule.subject + rule.number

def test_gened_attribute_filter():
    bs = load_program('2025-2026', 'CIS-BS')  # its CM electives exclude CM 101
    own = {s.code() for s in bs.available_courses()}
    with_refs = {s.code() for s in bs.available_courses(include_refs=True)}
    assert 'CM 101' not in own and 'CM 101' in with_refs  # KSSR general education course

def test_applies_to():
    gened = load_program('2020-2021', 'GENED')
    ba = [s.header for s in gened.sections if s.applies('BA') and s.applies_to]
    bs = [s.header for s in gened.sections if s.applies('BS') and s.applies_to]
    assert len(ba) == 1 and len(bs) == 1 and ba != bs
