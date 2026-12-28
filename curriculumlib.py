import xml.etree.ElementTree as ET
from os import listdir
from os import walk
from os import path
from collections import defaultdict

ns = '{https://csmp.missouriwestern.edu}'

class Topic:
    def __init__(self, dt, id, parentid='', standardid=''):
      self.text = dt.text
      self.id = id
      self.covered_by = set()
      self.parentid = parentid
      self.standardid = standardid
      self.importance = dt.attrib['importance'] if 'importance' in dt.attrib else None

      self.coverages = []
      for coverage in dt.findall(ns + 'covers'):
        self.coverages.append(coverage.attrib)

      self.subtopics = []
      for topict in dt.findall(ns + 'topic'):
        self.subtopics.append(Topic(topict, id + '/' + str(len(self.subtopics)+1), parentid, standardid))

      self.subsumptions = []
      for subsumption in dt.findall(ns + 'subsumes'):
        self.subsumptions.append(subsumption.attrib)

    def add_coverage(self, syllabus):
        """record if the given syllabus covers this topic"""
        for subtopic in self.subtopics:
            subtopic.add_coverage(syllabus)

        for subsumption in self.subsumptions:
            topicid = tuple(subsumption['id'].split(','))
            kaid = tuple(subsumption['knowledgeArea'].split(','))
            # todo: locate subsumed topic and add coverages
            # need to load standard, but standards must be stored in memory
            # need to separate loading from files from memory storage of all curriculum content, load at start of app
            # issue

        coverages = syllabus.get_topic_coverages()
        for oid in coverages:
            for coverage in coverages[oid]:
                # todo: wrong filename (.xml) and ka name not being checked
                if self.standardid == coverage['standard'] and \
                        str(self.id) == coverage['id'] and \
                        self.parentid == coverage['knowledgeArea']:
                    self.covered_by.add((syllabus.subject, syllabus.number, oid))

    def coverage(self):
        """determines the extent to which this topic is covered by recoreded syllabi"""
        if self.covered_by: # covered by something
            return 1
        if not self.subtopics: # not covered by anything and no subtopics for partial coverage
            return 0
        # determine proportion of covered subtopics
        total = 0
        for subtopic in self.subtopics:
            total += subtopic.coverage()
        return total / len(self.subtopics)


class Outcome:
    def __init__(self, dt, id, parentid='', standardid=''):
      self.text = dt.text
      self.id = id
      self.parentid = parentid
      self.standardid = standardid
      self.covered_by = set()
      self.importance = dt.attrib['importance'] if 'importance' in dt.attrib else None
      self.mastery_level = dt.attrib['mastery_level'] if 'mastery_level' in dt.attrib else None

      self.coverages = []
      for coverage in dt.findall(ns + 'covers'):
        self.coverages.append(coverage.attrib)

      self.subsumptions = []
      for subsumption in dt.findall(ns + 'subsumes'):
        self.subsumptions.append(subsumption.attrib)

    def add_coverage(self, syllabus):
        """record if the given syllabus covers this outcome """
        coverages = syllabus.get_outcome_coverages()
        for oid in coverages:
            for coverage in coverages[oid]:
                # todo: wrong filename (.xml) and ka name not being checked
                if self.standardid == coverage['standard'] and \
                        str(self.id) == coverage['id'] and \
                        self.parentid == coverage['knowledgeArea']:
                    self.covered_by.add((syllabus.subject, syllabus.number, oid))

class KnowledgeArea:
    def __init__(self, dt, parentid = None, standardid=None):
      self.id = dt.attrib['id']
      self.standardid = standardid
      self.fullid = parentid + '/' + self.id if parentid else self.id
      self.name = dt.attrib['name'] if 'name' in dt.attrib else ''
      self.kas = {}
      for kat in dt.findall(ns + 'knowledgeArea'):
        ka = KnowledgeArea(kat, self.fullid, standardid)
        self.kas[ka.id] = ka

      self.topics = list()
      for topict in dt.findall(ns + 'topic'):
        # an explicit id (the label printed in the standard) overrides position
        self.topics.append(Topic(topict, topict.get('id', str(len(self.topics)+1)), self.fullid, standardid))

      self.outcomes = list()
      for outcomet in dt.findall(ns + 'outcome'):
        self.outcomes.append(Outcome(outcomet, outcomet.get('id', len(self.outcomes)+1), self.fullid, standardid))

    def outcome_lookup(self, kas, oid):
        """find topic in this ka"""
        if kas:
          if not self.kas or kas[0] not in self.kas:
            return None
          return self.kas[kas[0]].outcome_lookup(kas[1:], oid)
        for outcome in self.outcomes:
          if str(outcome.id) == str(oid):
            return outcome

    def topic_lookup(self, kas = (), topics = ()):
        """find topic in this ka"""
        if kas:
          if not self.kas or kas[0] not in self.kas:
            return None
          return self.kas[kas[0]].topic_lookup(kas[1:], topics)
        topic = None
        # first level matches by id (explicit or positional), deeper levels by position
        matches = [t for t in self.topics if str(t.id) == str(topics[0])] if topics else []
        if topics:
          if not matches:
            return None
          topic = matches[0]
          topics = topics[1:]
        search_topics = topic.subtopics if topic else self.topics
        while topics:
          id = int(topics[0])
          if not search_topics or id > len(search_topics):
            return None
          topic = search_topics[int(topics[0])-1]
          search_topics = topic.subtopics
          topics = topics[1:]
        return topic

    def add_coverage(self, syllabus):
        """ record what outcomes are covered by the given syllabus """
        for ka in self.kas:
            self.kas[ka].add_coverage(syllabus)
        for outcome in self.outcomes:
            outcome.add_coverage(syllabus)
        for topic in self.topics:
            topic.add_coverage(syllabus)

    def outcome_coverage(self):
        """ determine the coverage level of this ka's outcomes from previously observed syllabi"""
        kas = 0
        total = 0
        for ka in self.kas:
            total += self.kas[ka].outcome_coverage()
            kas += 1

        covered = 0
        for outcome in self.outcomes:
            if outcome.covered_by:
                covered += 1
        if self.outcomes:
            total += covered / len(self.outcomes)
            kas += 1
        if kas:
            return total / kas

        return 1

    def topic_coverage(self):
        """ determine the coverage level of this ka's topics from previously observed syllabi"""
        kas = 0
        total = 0
        for ka in self.kas:
            total += self.kas[ka].topic_coverage()
            kas += 1

        covered = 0
        for topic in self.topics:
            covered += topic.coverage()
        if covered:
            total += covered / len(self.topics)
            kas += 1
        if kas:
            return total / kas

        return 0

class Standard:
    """Represents an external standard for curriculum content and objectives"""
    def __init__(self, xmlfile, id):
      dt = ET.parse(xmlfile).getroot()
      self.id = id
      self.name = dt.find(ns + 'name').text
      self.body = dt.find(ns + 'body').text
      self.version = dt.find(ns + 'version').text
      self.url = dt.find(ns + 'documentUrl').text
      self.kas = {}
      for kat in dt.findall(ns + 'knowledgeArea'):
        ka = KnowledgeArea(kat, None, id)
        self.kas[ka.id] = ka

    def outcome_coverage_lookup(self, coverage):
      return self.outcome_lookup(coverage['knowledgeArea'].split('/'), int(coverage['id']))

    def outcome_lookup(self, kas, oid):
      if kas and self.kas and kas[0] in self.kas:
        return self.kas[kas[0]].outcome_lookup(kas[1:], oid)

    def topic_coverage_lookup(self, coverage):
      return self.topic_lookup(coverage['knowledgeArea'].split('/'), coverage['id'].split('/'))

    def topic_lookup(self, kas = (), topics = ()):
      if kas and self.kas and kas[0] in self.kas:
        return self.kas[kas[0]].topic_lookup(kas[1:], topics)

    def add_coverage(self, syllabus):
      """adds coverage from syllabus to each topic/outcome"""
      for ka in self.kas:
          self.kas[ka].add_coverage(syllabus)

    def outcome_coverage(self):
      total = 0
      for ka in self.kas:
          total += self.kas[ka].outcome_coverage()
      return total / len(self.kas)

    def topic_coverage(self):
      total = 0
      for ka in self.kas:
          total += self.kas[ka].topic_coverage()
      return total / len(self.kas)

########################################################################
# Courses
########################################################################

DEFAULT_CREDITS = 3  # assumed hours of a course with no file here (outside CIS) and no stated credits


def _number(value):
    """an attribute's number as int when whole, else float"""
    f = float(value)
    return int(f) if f.is_integer() else f


def _text(element):
    return ' '.join(element.text.split()) if element is not None and element.text else None


class Syllabus:
    """ A course version from courses/<SUBJECT><NUMBER>-<fall year>.xml: title, subject, number, credit
      and workload hours, when it is offered, schedule type, catalog description, attributes (general
      education codes), prerequisites, objectives and outline topics.

      ay is the academic year the course was loaded for; start_year and end_year (None while
      current) give the catalogs this version appears in."""
    def __init__(self, ay, xmlfile):
      dt = ET.parse(xmlfile).getroot()
      self.ay = ay
      self.path = xmlfile if isinstance(xmlfile, str) else getattr(xmlfile, 'name', None)
      self.start_year = dt.attrib.get('startYear')
      self.end_year = dt.attrib.get('endYear')
      self.college = _text(dt.find(ns + 'college'))
      self.title = _text(dt.find(ns + 'title'))
      self.subject = dt.find(ns + 'subject').text
      self.number = dt.find(ns + 'number').text
      self.credit_hours = _number(dt.attrib.get('creditHoursLecture', 3)) + \
              _number(dt.attrib.get('creditHoursLab', 0)) + \
              _number(dt.attrib.get('creditHoursOther', 0))
      self.workload_hours = _number(dt.attrib.get('workloadHoursLecture', 3))
      if 'workloadHoursExpected' in dt.attrib:
          self.workload_hours = _number(dt.attrib['workloadHoursExpected'])
      self.offered = list()
      for semestert in dt.findall(ns + 'offered'):
        semester = semestert.text
        if semester == 'spring':
            self.offered.append('spring-even')
            self.offered.append('spring-odd')
        elif semester == 'fall':
            self.offered.append('fall-even')
            self.offered.append('fall-odd')
        else:
            self.offered.append(semester)
      self.scheduleType = _text(dt.find(ns + 'scheduleType'))
      self.catalogDescription = _text(dt.find(ns + 'catalogDescription'))
      self.attributes = {a.attrib['code']: _text(a) for a in dt.findall(ns + 'courseAttribute')}
      prereqs = dt.find(ns + 'prerequisites')
      self.prerequisite_courses = set()
      self.prerequisites = self._prerequisite_text(prereqs, ' and ') if prereqs is not None else None
      self.objectives = list()
      for objlist in dt.findall(ns + 'objectives'):
        for objectivet in objlist.findall(ns + 'objective'):
          self.objectives.append(Outcome(objectivet, len(self.objectives)+1))
      self.topics = list()
      for outline in dt.findall(ns + 'outline'):
        for topict in outline.findall(ns + 'topic'):
          self.topics.append(Topic(topict, str(len(self.topics)+1)))

    def _prerequisite_text(self, element, joiner):
        """readable prerequisites ("MA 116 (C or better) or ..."); records named courses"""
        if len(element) == 0:
            return _text(element)
        parts = []
        for child in element:
            tag = child.tag[len(ns):]
            if tag == 'prerequisiteCourse':
                code = (child.find(ns + 'subject').text, child.find(ns + 'number').text)
                self.prerequisite_courses.add(code)
                notes = []
                if child.attrib.get('minimumGrade', 'pass') != 'pass':
                    notes.append(child.attrib['minimumGrade'] + ' or better')
                if child.attrib.get('corequisite') == 'true':
                    notes.append('may be taken concurrently')
                parts.append(' '.join(code) + (' (' + ', '.join(notes) + ')' if notes else ''))
            elif tag == 'prerequisiteGeneral':
                parts.append(_text(child))
            elif tag in ('prerequisiteConjunction', 'prerequisiteDisjunction'):
                inner = self._prerequisite_text(child, ' and ' if tag == 'prerequisiteConjunction' else ' or ')
                parts.append('(' + inner + ')' if len(child) > 1 and len(element) > 1 else inner)
        return joiner.join(p for p in parts if p)

    def code(self):
        return self.subject + ' ' + self.number

    def __eq__(self, other):
        return isinstance(other, Syllabus) and \
                (self.subject, self.number, self.start_year) == (other.subject, other.number, other.start_year)

    def __hash__(self):
        return hash((self.subject, self.number, self.start_year))

    def __repr__(self):
        return '<Syllabus ' + self.code() + ' ' + str(self.start_year) + '>'

    def get_topic_coverages(self):
        coverages = {}
        queue = self.topics
        while queue:
            # pop off topic
            topic = queue[0]
            queue = queue[1:]
            # update coverages
            coverages[topic.id] = topic.coverages
            # queue up subtopics
            queue.extend(topic.subtopics)
        return coverages

    def get_outcome_coverages(self):
        coverages = {}
        for outcome in self.objectives:
            coverages[outcome.id] = outcome.coverages
        return coverages


########################################################################
# Programs (schema/program.xsd)
########################################################################

def _attr_number(dt, name):
    return _number(dt.attrib[name]) if name in dt.attrib else None


def _notes(dt):
    return dt.attrib.get('notes', '').split()


class CourseFilter:
    """courses selected by subject, number range and/or course attribute, less any excluded"""
    def __init__(self, dt):
        self.subjects = dt.attrib.get('subject', '').split()
        self.min_number = int(dt.attrib['minNumber']) if 'minNumber' in dt.attrib else None
        self.max_number = int(dt.attrib['maxNumber']) if 'maxNumber' in dt.attrib else None
        self.attribute = dt.attrib.get('courseAttribute')
        self.excludes = {(e.find(ns + 'subject').text, e.find(ns + 'number').text) for e in dt.findall(ns + 'exclude')}
        self.notes = _notes(dt)

    def matches(self, syllabus):
        if self.subjects and syllabus.subject not in self.subjects:
            return False
        number = int(syllabus.number[:3])
        if self.min_number is not None and number < self.min_number:
            return False
        if self.max_number is not None and number > self.max_number:
            return False
        if self.attribute and self.attribute not in syllabus.attributes:
            return False
        return (syllabus.subject, syllabus.number) not in self.excludes


class Rule:
    """one requirement rule; kind is the element name (course, allOf, anyOf, choose, requirement, programRef)"""
    kind = None

    def __init__(self, program, dt):
        self.program = program
        self.notes = _notes(dt)

    def rules(self):
        return []

    def min_hours(self):
        return 0

    def max_hours(self):
        return self.min_hours()

    def courses(self):
        """the course rules within this rule"""
        out = []
        for rule in self.rules():
            out.extend(rule.courses())
        return out


class CourseRule(Rule):
    kind = 'course'

    def __init__(self, program, dt):
        Rule.__init__(self, program, dt)
        self.subject = dt.find(ns + 'subject').text
        self.number = dt.find(ns + 'number').text
        self.cross_listed = [(c.find(ns + 'subject').text, c.find(ns + 'number').text) for c in dt.findall(ns + 'crossListed')]
        self.title = _text(dt.find(ns + 'title'))
        self.min_credits = _attr_number(dt, 'minCredits')
        self.max_credits = _attr_number(dt, 'maxCredits')
        self.minimum_grade = dt.attrib.get('minimumGrade')
        self.concurrent = dt.attrib.get('concurrent') == 'true'

    @property
    def course(self):
        """the Syllabus in effect for the program's year, or None (e.g. courses outside CIS)"""
        try:
            return load_syllabus(self.program.ay, self.subject, self.number)
        except LookupError:
            return None

    def min_hours(self):
        if self.min_credits is not None:
            return self.min_credits
        course = self.course
        return course.credit_hours if course else DEFAULT_CREDITS

    def max_hours(self):
        return self.max_credits if self.max_credits is not None else self.min_hours()

    def courses(self):
        return [self]


class GroupRule(Rule):
    """allOf (every rule) or anyOf (one of the rules)"""
    def __init__(self, program, dt):
        Rule.__init__(self, program, dt)
        self.kind = dt.tag[len(ns):]
        self.label = dt.attrib.get('label')
        self.stated_min_hours = _attr_number(dt, 'statedMinHours')
        self.stated_max_hours = _attr_number(dt, 'statedMaxHours')
        self.items = _rules(program, dt)

    def rules(self):
        return self.items

    def _alternatives(self):
        # alternatives stated only in words ("A course above MA 112") have no hours of their own
        return [r for r in self.items if not (isinstance(r, RequirementRule) and r.min_credits is None)] or self.items

    def min_hours(self):
        if self.kind == 'allOf':
            return sum(r.min_hours() for r in self.items)
        return min((r.min_hours() for r in self._alternatives()), default=0)

    def max_hours(self):
        if self.kind == 'allOf':
            return sum(r.max_hours() for r in self.items)
        return max((r.max_hours() for r in self._alternatives()), default=0)


class ChooseRule(Rule):
    """a number of courses or credits from the listed rules and/or courses matching filters"""
    kind = 'choose'

    def __init__(self, program, dt):
        Rule.__init__(self, program, dt)
        self.label = dt.attrib.get('label')
        self.min_courses = int(dt.attrib['minCourses']) if 'minCourses' in dt.attrib else None
        self.max_courses = int(dt.attrib['maxCourses']) if 'maxCourses' in dt.attrib else None
        self.min_credits = _attr_number(dt, 'minCredits')
        self.max_credits = _attr_number(dt, 'maxCredits')
        self.stated_min_hours = _attr_number(dt, 'statedMinHours')
        self.stated_max_hours = _attr_number(dt, 'statedMaxHours')
        self.items = _rules(program, dt)
        self.filters = [CourseFilter(f) for f in dt.findall(ns + 'courseFilter')]

    def rules(self):
        return self.items

    def matching_courses(self):
        """courses in effect for the program's year that a filter selects"""
        if not self.filters:
            return set()
        return {s for s in load_syllabi(self.program.ay) if any(f.matches(s) for f in self.filters)}

    def _course_hours(self, count, largest):
        hours = sorted(r.min_hours() if not largest else r.max_hours() for r in self.items)
        if largest:
            hours.reverse()
        hours += [DEFAULT_CREDITS] * max(0, count - len(hours))  # filtered courses
        return sum(hours[:count])

    def min_hours(self):
        if self.min_credits is not None:
            return self.min_credits
        if self.min_courses is not None:
            return self._course_hours(self.min_courses, False)
        return self.stated_min_hours or 0

    def max_hours(self):
        if self.max_credits is not None:
            return self.max_credits
        if self.max_courses is not None:
            return self._course_hours(self.max_courses, True)
        if self.stated_max_hours is not None:
            return self.stated_max_hours
        return self.min_hours()


class RequirementRule(Rule):
    """a requirement stated in words; its hours overlap other rules, so it adds no hours itself"""
    kind = 'requirement'

    def __init__(self, program, dt):
        Rule.__init__(self, program, dt)
        self.type = dt.attrib['type']
        self.text = _text(dt)
        self.min_credits = _attr_number(dt, 'minCredits')
        self.max_credits = _attr_number(dt, 'maxCredits')
        self.minimum_grade = dt.attrib.get('minimumGrade')
        self.minimum_gpa = _attr_number(dt, 'minimumGPA')


class ProgramRefRule(Rule):
    """all requirements of another program, usually a component (GENED, CAS-BS, ...)"""
    kind = 'programRef'

    def __init__(self, program, dt):
        Rule.__init__(self, program, dt)
        self.ref = dt.attrib['ref']
        self.text = _text(dt)

    @property
    def target(self):
        """the referenced program's version for the same year, or None if there is none"""
        try:
            return load_program(self.program.ay, self.ref)
        except LookupError:
            return None


RULES = {'course': CourseRule, 'allOf': GroupRule, 'anyOf': GroupRule, 'choose': ChooseRule,
         'requirement': RequirementRule, 'programRef': ProgramRefRule}


def _rules(program, dt):
    return [RULES[c.tag[len(ns):]](program, c) for c in dt if c.tag[len(ns):] in RULES]


class ProgramSection:
    def __init__(self, program, dt):
      self.header = dt.attrib.get('header')
      self.applies_to = dt.attrib.get('appliesTo', '').split()
      self.stated_min_hours = _attr_number(dt, 'statedMinHours')
      self.stated_max_hours = _attr_number(dt, 'statedMaxHours')
      self.notes = _notes(dt)
      self.description = _text(dt.find(ns + 'description'))
      self.rules = _rules(program, dt)
      self.sections = [ProgramSection(program, s) for s in dt.findall(ns + 'section')]

    def applies(self, degree):
      """whether the section applies to a degree (abbreviation such as BS or AA); None means any"""
      if not self.applies_to or degree is None:
          return True
      level = 'bachelor' if degree.startswith('B') else 'associate' if degree.startswith('A') else None
      return degree in self.applies_to or level in self.applies_to

    def all_rules(self, degree=None):
      """rules of this section and its subsections that apply to the degree"""
      if not self.applies(degree):
          return []
      out = list(self.rules)
      for section in self.sections:
          out.extend(section.all_rules(degree))
      return out

    def max_hours(self):
      return sum(r.max_hours() for r in self.all_rules())

    def min_hours(self):
      return sum(r.min_hours() for r in self.all_rules())


class Program:
    """ A program version from programs/<college>/<CODE>-<fall year>.xml: a degree, minor, certificate
      or component (requirements other programs include with programRef).

      Hours are computed from the program's own rules: courses (credit hours from their course files,
      else DEFAULT_CREDITS), allOf, anyOf and choose rules. Requirements stated in words and programRefs
      add no hours; stated_min_hours/stated_max_hours are the totals the catalog prints."""
    def __init__(self, ay, xmlfile):
      dt = ET.parse(xmlfile).getroot()
      self.ay = ay
      self.path = xmlfile if isinstance(xmlfile, str) else getattr(xmlfile, 'name', None)
      self.code = dt.attrib.get('code')
      self.name = dt.attrib['name']
      self.type = dt.attrib.get('type')
      self.degree = dt.attrib.get('degree')
      self.college = dt.attrib.get('college')
      self.department = dt.attrib.get('department')
      self.base = dt.attrib.get('base')
      self.start_year = dt.attrib.get('startYear')
      self.end_year = dt.attrib.get('endYear')
      self.supersedes = dt.attrib.get('supersedes')
      self.stated_min_hours = _attr_number(dt, 'statedMinHours')
      self.stated_max_hours = _attr_number(dt, 'statedMaxHours')
      self.description = _text(dt.find(ns + 'description'))
      self.parent = load_program(ay, dt.attrib['parent']) if dt.attrib.get('parent') else None
      self.sections = [ProgramSection(self, s) for s in dt.findall(ns + 'section')]
      self.footnotes = {f.attrib['id']: _text(f) for f in dt.findall(ns + 'footnote')}

    def __repr__(self):
        return '<Program ' + str(self.code) + ' ' + str(self.start_year) + '>'

    def all_rules(self, degree=None):
        """the program's rules (sections that apply to the degree), with nested rules"""
        out = []
        queue = [r for s in self.sections for r in s.all_rules(degree)]
        while queue:
            rule = queue.pop(0)
            out.append(rule)
            queue = rule.rules() + queue
        return out

    def references(self):
        """programRef rules of this program"""
        return [r for r in self.all_rules() if r.kind == 'programRef']

    def max_hours(self):
        total = self.parent.max_hours() if self.parent else 0
        for section in self.sections:
            total += section.max_hours()
        return total

    def min_hours(self):
        total = self.parent.min_hours() if self.parent else 0
        for section in self.sections:
            total += section.min_hours()
        return total

    def available_courses(self, include_refs=False, degree=None, _seen=None):
        """returns syllabi for all courses that can be taken for credit within this program: courses
        named by its rules (those with a course file) and courses its filters select. With include_refs,
        also those of the programs it references, keeping only their sections that apply to this
        program's degree."""
        degree = degree or self.degree
        seen = _seen if _seen is not None else set()
        seen.add(self.code)
        courses = set() if not self.parent else self.parent.available_courses(include_refs, degree, seen)
        for rule in self.all_rules(degree):
            if rule.kind == 'course' and rule.course:
                courses.add(rule.course)
            elif rule.kind == 'choose':
                courses.update(rule.matching_courses())
            elif rule.kind == 'programRef' and include_refs and rule.ref not in seen:
                target = rule.target
                if target:
                    courses.update(target.available_courses(True, degree, seen))
        return courses


class Section:
    def __init__(self,course,section,instructorId,maxEnrollment,startTime=None,endTime=None,days=[],building=None,room=None,workloadHours=None):
        self.course = course
        self.section = section
        self.instructorId = instructorId
        self.maxEnrollment = maxEnrollment
        self.startTime = startTime
        self.endTime = endTime
        self.days = days
        self.building = building
        self.room = room
        self.workload_hours = workloadHours if workloadHours else course.workload_hours

    def duration(self):
        if not self.startTime or not self.endTime:
            return 0
        h1, m1 = map(int, self.startTime.split(':'))
        h2, m2 = map(int, self.endTime.split(':'))
        if h1 < 8:
            h1 += 12
            h2 += 12
        elif h2 < h1:
            h2 += 12
        return (60*(h2 - h1) + (m2 - m1))

    def conflicts_with(self, otherSection):
        if not self.startTime or \
                not self.endTime or \
                not otherSection.startTime or \
                not otherSection.endTime:
            return False # at least one course does not meet at a scheduled time

        if not (set(self.days) & set(otherSection.days)):
            return False # no intersecting days

        h1, m1 = map(int, self.startTime.split(':'))
        h2, m2 = map(int, self.endTime.split(':'))
        if h1 < 8:
            h1 += 12
            h2 += 12
        elif h2 < h1:
            h2 += 12
        m1 += h1*60
        m2 += h2*60
        oh1, om1 = map(int, otherSection.startTime.split(':'))
        oh2, om2 = map(int, otherSection.endTime.split(':'))
        if oh1 < 8:
            oh1 += 12
            oh2 += 12
        elif oh2 < oh1:
            oh2 += 12
        om1 += oh1*60
        om2 += oh2*60
        
        return (m1 >= om1 and m1 < om2) or (om1 >= m1 and om1 < m2)

class Instructor:
    def __init__(self, instructorId, name, releases={}):
        self.id = instructorId
        self.name = name
        self.releases = releases


########################################################################
# Loading
########################################################################

# where the library's data folders (courses/, programs/, standards/, rosters/, schedules/) are
data_dir = path.dirname(path.abspath(__file__))

_cache = {}


def clear_cache():
    """forget loaded files (after changing data_dir or the files)"""
    _cache.clear()


def _in_effect(start, end, ay):
    """whether a version listed in catalogs start..end (end None while current) applies to ay"""
    return start is not None and start <= ay and (end is None or ay <= end)


def _versions(folder):
    """[(code, startYear, endYear, path)] for the versioned files in data_dir/folder (recursively)"""
    key = ('versions', data_dir, folder)
    if key not in _cache:
        found = []
        for root, dirs, files in walk(path.join(data_dir, folder)):
            dirs.sort()
            for filename in sorted(files):
                if filename.endswith('.xml'):
                    filepath = path.join(root, filename)
                    dt = ET.parse(filepath).getroot()
                    if folder == 'courses':
                        code = (dt.find(ns + 'subject').text, dt.find(ns + 'number').text)
                    else:
                        code = dt.attrib.get('code', filename[:-4])
                    found.append((code, dt.attrib.get('startYear'), dt.attrib.get('endYear'), filepath))
        _cache[key] = found
    return _cache[key]


def _load(cls, ay, filepath):
    key = (cls.__name__, ay, filepath)
    if key not in _cache:
        _cache[key] = cls(ay, filepath)
    return _cache[key]


def load_standard(name, ay=None):
    standard = Standard(open(path.join(data_dir, 'standards', name + '.xml')), name)
    if ay:
      for syllabus in load_syllabi(ay):
         standard.add_coverage(syllabus)
    return standard

def load_standards():
    standards = {}
    for filename in sorted(listdir(path.join(data_dir, 'standards'))):
        if filename.endswith('.xml'):
            standards[filename[0:-4]] = Standard(open(path.join(data_dir, 'standards', filename)), filename[0:-4])
    return standards

def load_syllabus(ay, subject, number):
    """ loads the version of the specified course in the catalog of academic year ay (20XX-20YY);
    raises LookupError if the course is not in that catalog"""
    for code, start, end, filepath in _versions('courses'):
        if code == (subject, str(number)) and _in_effect(start, end, ay):
            return _load(Syllabus, ay, filepath)
    raise LookupError('no ' + subject + ' ' + str(number) + ' in the ' + ay + ' catalog')

def load_syllabi(ay):
    """ returns a list containing syllabi for every course in the specified academic year's catalog
    Args:
        ay: academic year (20XX-20YY where YY=XX+1)
    """
    return [_load(Syllabus, ay, filepath) for code, start, end, filepath in _versions('courses')
            if _in_effect(start, end, ay)]

def load_program(ay, code):
    """ loads the version of a program (by code, e.g. CIS-BS or GENED) in the catalog of academic year ay;
    raises LookupError if the program is not in that catalog"""
    for pcode, start, end, filepath in _versions('programs'):
        if pcode == code and _in_effect(start, end, ay):
            return _load(Program, ay, filepath)
    raise LookupError('no program ' + code + ' in the ' + ay + ' catalog')

def load_programs(ay, type=None, college=None):
    """ returns {code: Program} for every program in the specified academic year's catalog,
    optionally only those of a type (degree, minor, certificate, component) or college (CAS, ...)"""
    programs = {}
    for code, start, end, filepath in _versions('programs'):
        if _in_effect(start, end, ay):
            program = _load(Program, ay, filepath)
            if (type is None or program.type == type) and (college is None or program.college == college):
                programs[code] = program
    return programs

def load_roster(ay):
    filename = path.join(data_dir, 'rosters', ay + '.xml')
    dt = ET.parse(filename).getroot()
    roster = []
    for instructort in dt.findall(ns + 'instructor'):
        instructorId = instructort.find(ns + 'id').text
        name = instructort.find(ns + 'name').text
        releases = {}
        for sectiont in instructort.findall(ns + 'release'):
            description = sectiont.find(ns + 'description').text
            hours = int(sectiont.find(ns + 'hours').text)
            releases[description] = hours
        instructor = Instructor(instructorId, name, releases)
        roster.append(instructor)
    return roster

def load_schedule(semester, year):
    """ loads schedules/<semester><year>.xml, e.g. load_schedule('fa', '25') for fall 2025 """
    if semester == 'fa':
        ay = '20'+year+'-20'+str(int(year)+1)
    else:
        ay = '20'+str(int(year)-1)+'-20'+year
    filename = path.join(data_dir, 'schedules', semester + year + '.xml')
    dt = ET.parse(filename).getroot()
    courses = defaultdict(list)
    for courset in dt.findall(ns + 'course'):
        subject = courset.find(ns + 'subject').text
        number = courset.find(ns + 'number').text
        course = load_syllabus(ay, subject, number)

        for sectiont in courset.findall(ns + 'section'):
            sectionNumber = sectiont.find(ns + 'sectionNumber').text
            instructorId = sectiont.find(ns + 'instructor').text
            maxEnrollment = sectiont.find(ns + 'max').text
            startTime = sectiont.find(ns + 'startTime')
            startTime = startTime.text if startTime is not None else None
            endTime = sectiont.find(ns + 'endTime')
            endTime = endTime.text if endTime is not None else None
            building = sectiont.find(ns + 'building')
            building = building.text if building is not None else None
            room = sectiont.find(ns + 'room')
            room = room.text if room is not None else None
            workload_hours = float(sectiont.attrib['workloadHoursExpected']) \
                    if 'workloadHoursExpected' in sectiont.attrib else course.workload_hours
            daysList = list()
            for days in sectiont.findall(ns + 'day'):
                day = days.text
                daysList.append(day)
            section = Section(course,sectionNumber,instructorId,maxEnrollment,days=daysList, workloadHours=workload_hours,
                    startTime=startTime, endTime=endTime, building=building, room=room)
            courses[course].append(section)
    return courses

def available_years():
    """ returns a sorted list of academic-year (20XX-20YY) strings for every catalog that course or
    program files come from (versions without endYear run through the latest catalog seen)"""
    years = set()
    for folder in ('courses', 'programs'):
        for code, start, end, filepath in _versions(folder):
            years.update(y for y in (start, end) if y)
    if not years:
        return []
    first, last = int(min(years)[:4]), int(max(years)[:4])
    return [str(y) + '-' + str(y + 1) for y in range(first, last + 1)]

def hours_per_semester(ay):
    """ goes through all the courses and adds up the hours per semester """
    # update to use credit hours instead of # of courses
    semesters = defaultdict(list)
    for course in load_syllabi(ay):
        for semester in course.offered:
            semesters[semester].append(course)
    ret = []
    for semester in semesters:
        ret.append((semester, sum(map((lambda course: course.workload_hours), semesters[semester]))))
    return ret


def courses_in_semester(ay, qsemester):
    """ the courses (as "CM111" strings) offered in a semester ('fa', 'sp' or 'su') of academic year ay """
    semesters = defaultdict(list)
    for course in load_syllabi(ay):
        for semester in course.offered:
            semesters[semester].append(course)
    if qsemester == 'su':
        qsemester = 'summer'
    elif qsemester == 'fa':
        if int(ay[-2:]) % 2 == 1: # spring is odd, thus fall is even
            qsemester = 'fall-even'
        else:
            qsemester = 'fall-odd'
    else:
        if int(ay[-2:]) % 2 == 0:
            qsemester = 'spring-even'
        else:
            qsemester = 'spring-odd'

    return set(map(lambda course: course.subject + str(course.number), semesters[qsemester]))
