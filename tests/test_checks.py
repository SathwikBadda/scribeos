import pytest

from app import checks, drugs, llm, slip, spoken, stt
from app.schemas import Allergy, Facts, Finding, FollowUp, Line, Medicine


def L(*texts):
    return [Line(id=f"L{i}", text=t) for i, t in enumerate(texts, 1)]


def med(name="Dolo", heard=None, strength="650 mg", frequency="1-0-1", duration="5 days", action="start", lines=("L1",), **k):
    return Medicine(name=name, heard=name if heard is None else heard, strength=strength, form="tablet", frequency=frequency,
                    food="", duration=duration, action=action, lines=list(lines), **k)


def facts(*meds, **k):
    base = dict(age="", sex="", complaints=[], history=[], allergies=[], vitals=[], diagnoses=[], medicines=list(meds),
                tests=[], advice=[], follow_up=FollowUp(text="", days="", lines=[]), doctor_lines=["L1"])
    return Facts(**{**base, **k})


def codes(f, lines):
    return {i.code for i in checks.check(f, lines)}


@pytest.mark.parametrize("text,n", [
    ("teen din se fever", 3), ("तीन दिन से बुखार", 3), ("మూడు రోజులు", 3), ("రెండుసార్లు", 2), ("Dolo six fifty", 650),
    ("six twenty five", 625), ("five hundred mg", 500), ("डेढ़ गोली", 1.5), ("dhai", 2.5), ("१०१ बुखार", 101), ("छह सौ पचास", 650),
    ("do goli", 2), ("Pan forty", 40), ("one hundred and thirty by eighty", 130), ("one hundred and thirty by eighty", 80), ("sixty five", 65), ("one fifty", 150), ("BP 120/80", 80), ("पांच दिन", 5),
])
def test_numbers(text, n):
    assert n in spoken.numbers_in(text)


def test_english_do_is_not_two():
    assert 2 not in spoken.numbers_in("do you have fever")


@pytest.mark.parametrize("text,want", [
    ("BD for five days", {2}), ("subah shaam lena", {2}), ("दिन में तीन बार", {3}), ("రోజుకు రెండుసార్లు", {2}), ("raat ko ek goli", {1}),
    ("ఉదయం రాత్రి వేసుకోండి", {2}), ("1-0-1", {2}), ("DIN में 3 बार", {3}), ("take it", set()), ("once daily", {1}),
])
def test_doses(text, want):
    assert spoken.doses_heard(text) == want


def test_clean_prescription_has_no_blockers():
    lines = L("Dolo six fifty, subah shaam, paanch din")
    assert not [i for i in checks.check(facts(med()), lines) if i.level == "block"]


def test_hindi_script_prescription_is_clean():
    lines = L("Dolo 650 सुबह शाम पांच दिन खाने के बाद लेना")
    assert not [i for i in checks.check(facts(med()), lines) if i.level == "block"]


@pytest.mark.parametrize("m,speech,code", [
    (med(strength="500 mg"), "Dolo 650 BD five days", "strength_not_heard"),
    (med(frequency="1-1-1"), "Dolo 650 BD five days", "frequency_mismatch"),
    (med(duration="7 days"), "Dolo 650 BD five days", "duration_not_heard"),
    (med(frequency=""), "Dolo 650 five days", "no_frequency"),
    (med(name="Augmentin"), "Dolo 650 BD five days", "not_heard"),
    (med(name="Pan", heard="Pan", strength="14 mg"), "Pan 14 BD five days", "odd_strength"),
    (med(strength="650 mg950 mg"), "Dolo 650 BD five days", "odd_strength"),
    (med(name="Azithrol", strength="500 mg"), "Azithrol 500 BD five days", "unknown_drug"),
    (med(), "Dolo 650 BD five days band kar do", "stop_or_start"),
    (med(), "Dolo 650 BD అది ఆపండి five days", "stop_or_start"),
])
def test_blockers(m, speech, code):
    assert code in codes(facts(m), L(speech))


def test_unknown_drug_suggests_but_never_swaps():
    f = facts(med(name="Azithrol", strength="500 mg"))
    issue = next(i for i in checks.check(f, L("Azithrol 500 BD five days")) if i.code == "unknown_drug")
    assert "Azithral" in issue.options and f.medicines[0].name == "Azithrol"


def test_two_medicines_in_one_line_are_read_separately():
    lines = L("Dolo 650 teen baar paanch din, Pan 40 subah ek baar paanch din")
    assert "frequency_mismatch" in codes(facts(med(frequency="1-0-0"), med("Pan", strength="40 mg", frequency="1-0-0")), lines)
    assert "frequency_mismatch" not in codes(facts(med(frequency="1-1-1"), med("Pan", strength="40 mg", frequency="1-0-0")), lines)


def test_allergy_conflict_and_duplicates():
    a = [Allergy(substance="Penicillin", status="present", lines=["L2"])]
    lines = L("Augmentin 625 BD five days", "mujhe penicillin se allergy hai")
    assert "allergy" in codes(facts(med("Augmentin", strength="625 mg"), allergies=a), lines)
    a[0].status = "absent"
    assert "allergy" not in codes(facts(med("Augmentin", strength="625 mg"), allergies=a), lines)
    lines = L("Dolo 650 BD five days, Sinarest BD five days")
    assert "duplicate" in codes(facts(med(), med("Sinarest", strength="")), lines)


def test_patient_only_medicine_needs_confirmation():
    assert "patient_said" in codes(facts(med(lines=["L2"])), L("Hello", "Dolo 650 BD five days liya tha"))


def test_medicine_added_by_doctor_skips_speech_checks_only():
    assert codes(facts(med(lines=[])), L("hello")) == set()
    assert "odd_strength" in codes(facts(med(strength="123 mg", lines=[])), L("hello"))


def test_bare_no_gets_its_question():
    f = facts(complaints=[Finding(text="Cough", duration="", status="absent", who="patient", lines=["L2"])])
    lines = L("Any cough?", "No doctor")
    assert checks.tidy(f, lines).complaints[0].lines == ["L1", "L2"]
    assert "negation" not in codes(f, lines)


def test_denial_without_a_no_is_flagged():
    f = facts(complaints=[Finding(text="Cough", duration="", status="absent", who="patient", lines=["L1"])])
    assert "negation" in codes(f, L("khansi bhi hai"))


def test_left_out_finds_missed_details():
    lines = L("Dolo 650 BD five days", "seene mein dard bhi hota hai", "Ecosprin bhi leta hoon", "okay thank you")
    assert [(x["id"], x["why"]) for x in checks.left_out(facts(med()), lines)] == [("L2", "detail"), ("L3", "medicine")]


def test_slip_keeps_dose_and_language():
    f = facts(med(), med("Avil", strength="25 mg", action="stop"), med("ORS", strength="", frequency="after each loose motion", duration=""))
    s = slip.build(f, "hi")
    assert [t["label"] for t in s["medicines"][0]["times"]] == ["सुबह", "रात"] and s["medicines"][0]["days"] == "5 दिन तक"
    assert s["stops"] == ["Avil 25 mg"] and s["medicines"][1]["words"] == "after each loose motion"
    assert set(slip.T["en"]) == set(slip.T["hi"]) == set(slip.T["te"])


def test_risky_claims_are_chosen_by_code():
    f = facts(med(), complaints=[Finding(text="Cough", duration="", status="absent", who="patient", lines=["L1"]),
                                 Finding(text="Fever", duration="", status="present", who="patient", lines=["L1"])])
    assert [c[0] for c in llm.risky_claims(f)] == ["medicines.0", "complaints.0"]


def test_transcript_parsers():
    assert [(l.speaker, l.text) for l in stt.split_text("Doctor: Kya hua?\nPatient: Fever hai")] == [("Doctor", "Kya hua?"), ("Patient", "Fever hai")]
    b = stt.parse_batch({"diarized_transcript": {"entries": [{"transcript": "Hi", "start_time_seconds": 0.1, "end_time_seconds": 1, "speaker_id": "0"}]}})
    assert (b[0].speaker, b[0].start) == ("Speaker 0", 0.1)
    w = [dict(text="Hello.", start=0, end=.4), dict(text="Fever", start=.5, end=.8), dict(text="hai", start=2.5, end=2.8)]
    assert [l.text for l in stt.split_sentences(w)] == ["Hello.", "Fever", "hai"]


def test_drug_list_is_well_formed():
    assert len(drugs.all_drugs()) > 150 and len(drugs.keyterms([])) <= 50
    assert drugs.find("Tab. Pan-D 40 mg").name == "Pan-D" and drugs.find("PAN 40").name == "Pan" and drugs.find("O2").name == "O2"


def test_units_are_not_always_mg():
    assert drugs.find("Thyronorm").labels()[2] == "50 mcg" and drugs.find("Dolo").labels() == ["500 mg", "650 mg"]
    f = checks.tidy(facts(med("Thyronorm", strength="50", frequency="1-0-0"), med("Dolo 650", strength="650")), L("Thyronorm 50 morning, Dolo 650"))
    assert [(m.name, m.strength) for m in f.medicines] == [("Thyronorm", "50 mcg"), ("Dolo", "650 mg")]
    assert "wrong_unit" in codes(facts(med("Thyronorm", strength="50 mg", frequency="1-0-0")), L("Thyronorm 50 mg subah five days"))


def test_dropped_temperature_is_noticed_on_a_cited_line():
    from app.schemas import Diagnosis, Vital
    lines = L("Temperature is 101. Looks like viral fever.")
    f = facts(diagnoses=[Diagnosis(text="Viral fever", certainty="suspected", lines=["L1"])])
    assert [x["why"] for x in checks.left_out(f, lines)] == ["number"]
    f.vitals = [Vital(name="Temperature", value="101", lines=["L1"])]
    assert checks.left_out(f, lines) == []


def test_strength_the_ai_dropped_blocks_signing():
    assert "strength_dropped" in codes(facts(med("Pan", strength="")), L("Pan 14 BD five days"))
    assert "no_strength" in codes(facts(med("Pan", strength="")), L("Pan BD five days"))


def test_dropped_tests_are_noticed_on_a_cited_line():
    from app.schemas import Diagnosis, Item
    lines = L("This could be dengue, not sure yet. Get NS1 and CBC done.", "X-ray hua tha?")
    f = facts(diagnoses=[Diagnosis(text="Dengue", certainty="suspected", lines=["L1"])])
    assert [(x["why"], x["found"]) for x in checks.left_out(f, lines)] == [("test", "NS1, CBC")]
    f.tests = [Item(text="NS1 antigen", lines=["L1"]), Item(text="CBC", lines=["L1"])]
    assert checks.left_out(f, lines) == []


def test_summary_must_match_what_was_said():
    from app.schemas import Item
    lines = L("teen din se fever hai")
    assert "summary" not in codes(facts(summary=[Item(text="Fever for 3 days.", lines=["L1"])]), lines)
    assert "summary" in codes(facts(summary=[Item(text="Fever for 5 days.", lines=["L1"])]), lines)
    assert "summary" in codes(facts(summary=[Item(text="Fever for 5 days.", lines=[])]), lines)


@pytest.mark.parametrize("heard,want", [("पैन", "Pan"), ("मेट्रोजिल", "Metrogyl"), ("सिप्लॉक्स", "Ciplox"), ("डोलो", "Dolo"), ("Telmer", "Telma"), ("మెట్‌ఫార్మిన్", "Metformin")])
def test_misheard_or_other_script_names_get_a_suggestion(heard, want):
    assert want in drugs.suggest(heard)


def test_brand_only_generic_is_known():
    assert drugs.find("Glipizide").name == "Glynase"


def test_dropped_follow_up_is_noticed():
    lines = L("एक CBC टेस्ट करवा लो, और 3 दिन बाद दिखाओ", "ek hafte baad aana")
    assert [(x["why"], x["found"]) for x in checks.left_out(facts(), lines)][1] == ("follow", "Review after 7 days")
    from app.schemas import Item
    assert checks.left_out(facts(tests=[Item(text="CBC", lines=["L1"])]), lines[:1])[0]["found"] == "Review after 3 days"


def test_no_allergy_is_kept_only_if_allergies_were_discussed():
    lines = L("Kisi dawa se allergy hai?", "Nahi", "BP theek hai")
    absent = lambda ids: facts(allergies=[Allergy(substance="", status="absent", lines=ids)])
    assert checks.tidy(absent(["L1", "L2"]), lines).allergies
    assert not checks.tidy(absent([]), lines).allergies and not checks.tidy(absent(["L3"]), lines).allergies
    assert checks.tidy(absent(["L1"]), L("किसी दवा से एलरजी है?")).allergies


def test_plain_words_become_standard_timing():
    assert checks.tidy(facts(med(frequency="3 times a day")), L("x")).medicines[0].frequency == "TDS"


def test_line_ids_are_normalised():
    known = {f"L{n}": "" for n in range(1, 12)}
    assert checks._line_ids(["L3, L4", "L8-L10", "L1", "L99"], known) == ["L3", "L4", "L8", "L9", "L10", "L1", "L99"]


def test_dropped_stop_instruction_is_never_offered_as_a_new_medicine():
    assert checks.left_out(facts(), L("Ciplox बंद कर दो।"))[0]["why"] == "stop"


def test_dropped_denial_is_noticed_with_its_question():
    lines = L("వాంతులు ఉన్నాయా?", "లేదు", "Any cough?", "No")
    f = facts(complaints=[Finding(text="Cough", duration="", status="absent", who="patient", lines=["L3", "L4"])])
    assert [x["text"] for x in checks.left_out(f, lines)] == ["వాంతులు ఉన్నాయా? లేదు"]


def test_summary_citing_a_bare_no_gets_the_question():
    from app.schemas import Item
    f = checks.tidy(facts(summary=[Item(text="Denies chest pain.", lines=["L2"])]), L("గుండె నొప్పి ఉందా?", "లేదు డాక్టర్."))
    assert f.summary[0].lines == ["L1", "L2"]


def test_stopping_and_starting_the_same_medicine_is_questioned():
    lines = L("Metformin 1000 morning night thirty days", "Glycomet stop")
    f = facts(med("Metformin", strength="1000 mg", duration="30 days"), med("Glycomet", strength="", frequency="", duration="", action="stop", lines=["L2"]))
    assert "stop_and_start" in codes(f, lines)
    f.medicines[1].name = f.medicines[1].heard = "Glynase"
    assert "stop_and_start" not in codes(f, L("Metformin 1000 morning night thirty days", "Glynase stop"))


@pytest.mark.parametrize("name,said,alt,level,option", [
    ("Glycomet", "Glycomet మందు ఆపండి.", "Glenease మందు ఆపండి.", "block", "Glynase"),   # the hint swapped a real medicine
    ("Dolo", "Dolo 650 दिन में 3 बार", "2 look 650 दिन में 3 बार", "check", None),        # the hint rescued it, but check
    ("Ciplox", "Ciplox बंद कर दो", "Ciclopix बंद कर दो", None, None),                     # same sound: no fuss
    ("Dolo", "Dolo 650 BD", "Dolo 650 BD", None, None), ("Dolo", "Dolo 650 BD", "", None, None),
])
def test_second_listen(name, said, alt, level, option):
    f = facts(med(name, strength="", frequency="", duration="", action="stop"))
    hits = [i for i in checks.check(f, [Line(id="L1", text=said, alt=alt)]) if i.code == "heard_differently"]
    assert [i.level for i in hits] == ([level] if level else []) and (not option or hits[0].options == [option])


def test_durations_and_units_print_in_english():
    f = checks.tidy(facts(med(duration="5 दिन"), med(duration="five days", strength="10 milligram"), med(duration="ek hafta"), med(duration="till better")), L("x"))
    assert [m.duration for m in f.medicines] == ["5 days", "5 days", "7 days", "till better"] and f.medicines[1].strength == "10 mg"


def test_dropped_food_instruction_is_noticed():
    issue = next(i for i in checks.check(facts(med()), L("Dolo 650 subah shaam khane ke baad paanch din")) if i.code == "food_dropped")
    assert issue.options == ["after food"]


def test_question_and_answer_are_reminded_once():
    assert len(checks.left_out(facts(), L("बुखार है क्या?", "नहीं, बुखार नहीं है।"))) == 1


def test_medicine_named_in_the_question_cites_it():
    lines = L("Metformin 500 వేసుకుంటున్నారా?", "అవును, రోజుకు ఒకసారి")
    f = checks.tidy(facts(med("Metformin", strength="500 mg", frequency="OD", duration="", action="current", lines=["L2"])), lines)
    assert f.medicines[0].lines == ["L1", "L2"] and "not_heard" not in codes(f, lines)
