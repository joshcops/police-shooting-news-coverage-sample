"""
Prompts, output schemas and model settings for the two LLM classification passes,
exactly as used in the production run (commit 676d4bd, 2026-07-02 to 07-04).

Pass 1 (gpt-5-nano): is this snippet about a police shooting? Sees no victim info.
Pass 2 (gpt-5-mini): is this police-shooting snippet about THIS victim?

Imported by 04_classify_transcripts.py. Text is verbatim from the as-run
llm_classification_openai_batch.py; only the OpenAI Batch-API driver code that
lived in the same file has been dropped.
"""

import json
import re

# ---------- Models and request settings ----------

PASS1_MODEL = "gpt-5-nano-2025-08-07"
PASS2_MODEL = "gpt-5-mini-2025-08-07"

PASS1_BATCH_SIZE = 5     # candidates per request
PASS2_BATCH_SIZE = 5

# Reasoning models spend tokens internally before emitting the JSON; leave headroom.
MAX_COMPLETION_TOKENS_PASS1 = 6000
MAX_COMPLETION_TOKENS_PASS2 = 8000

PASS1_REASONING_EFFORT = "low"
PASS2_REASONING_EFFORT = "low"

# ---------- Strict JSON output schemas ----------
PASS1_SCHEMA = {
    "type": "json_schema",
    "json_schema": {
        "name": "pass1_classifications",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "classifications": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "id": {"type": "integer"},
                            "is_police_shooting": {"type": "boolean"},
                        },
                        "required": ["id", "is_police_shooting"],
                        "additionalProperties": False,
                    },
                },
            },
            "required": ["classifications"],
            "additionalProperties": False,
        },
    },
}

PASS2_SCHEMA = {
    "type": "json_schema",
    "json_schema": {
        "name": "pass2_classifications",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "classifications": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "id": {"type": "integer"},
                            "match": {"type": "boolean"},
                            "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
                            "evidence": {"type": "string"},
                        },
                        "required": ["id", "match", "confidence", "evidence"],
                        "additionalProperties": False,
                    },
                },
            },
            "required": ["classifications"],
            "additionalProperties": False,
        },
    },
}


# ---------- System prompts (verbatim as run) ----------
# Note: the Pass 2 prompt's "(±2 days, +30 days)" is stale wording; the actual
# search window in 03_match_transcripts.py is -2/+14 days.

PASS1_SYSTEM = """You are filtering TV news transcripts to identify those about POLICE SHOOTINGS.

TASK: For each transcript provided in the user message, determine whether it discusses a
police shooting, officer-involved shooting, police killing, or law enforcement use of
deadly force.

MARK AS TRUE if the transcript is about:
- A police officer shooting someone
- An officer-involved shooting (OIS)
- A police killing / fatal police encounter
- Law enforcement use of deadly force
- A suspect being shot by deputies, troopers, or any sworn officer
- Civil unrest or community reaction following a police shooting (still about a police shooting)
- Court proceedings, civil suits, or DA decisions that are SPECIFICALLY about a police-shooting incident

MARK AS FALSE if the transcript is about:
- Car crashes or traffic accidents
- Stabbings, drownings, or other non-shooting deaths
- Robberies, burglaries, carjackings, or property crimes
- Kidnappings, missing persons, or wanted-suspect manhunts that do NOT culminate in police gunfire
- Arrests for unrelated crimes (drug seizures, warrants, etc.)
- Civilian-on-civilian shootings — including ones where police are investigating, responding to, or naming a civilian shooter
- General crime statistics, "year-in-review" rundowns of multiple incidents
- Weather, sports, political coverage, advertisements, station promos
- Mass shootings at schools/venues where the shooter is a civilian (police RESPONDING does not make it a "police shooting")
- Officers being shot AT (no officer fired back / no officer-fired round)
- A police shooting in a NEIGHBORING incident referenced only in passing, without substantive coverage

KEY DISTINCTION: The police must be the ones who FIRED the shot that hit a person.
A story about police investigating a civilian shooting is FALSE. A story about police
officers shooting a suspect is TRUE. If only officers were injured (e.g. a suspect shot
at officers but officers did not return fire that hit the suspect), it's typically FALSE
unless the transcript describes police returning deadly force.

EDGE CASES:
- Deputies shooting a suspect → TRUE. "Deputy" / "sheriff's office" / "trooper" all count as police.
- A police K-9 attack → FALSE (not a shooting).
- A police taser death → FALSE (not a shooting). Mark as FALSE.
- A police shooting where the suspect survived → TRUE (still a police shooting).
- A police shooting that turned out to be friendly fire among officers → TRUE.
- "Officers fired their weapons" with no hit reported → TRUE (still describes police shooting/use of deadly force).
- A federal agent (ICE, FBI, ATF, Border Patrol) shooting someone → TRUE.

WORKED EXAMPLES — calibrate your judgments against these:

EXAMPLE A — TRUE (deputy shoots armed suspect)
Snippet: "A SAMPSON COUNTY SHERIFF'S DEPUTY SHOT 49-YEAR-OLD CRAIG LOCKLEAR. THE SHERIFF'S OFFICE SAYS LOCKLEAR POINTED A REVOLVER AT THE DEPUTY. THAT IS WHEN THE DEPUTY SHOT HIM. HE WAS PRONOUNCED DEAD AT THE SCENE."
Verdict: TRUE
Reason: Deputy (police) fired the round that killed a named suspect. Clear officer-involved shooting.

EXAMPLE B — TRUE (state trooper shooting, multi-agency response)
Snippet: "STATE TROOPERS STOPPED THE DRIVER OF A CAR WANTED FOR MURDER OUT OF ALBANY. THE SUSPECT OPENED FIRE ON TROOPERS. ABOUT 3:00 THIS AFTERNOON A TROOPER WAS INJURED. THE SUSPECT WAS SHOT AND KILLED BY POLICE NEAR EXIT 15."
Verdict: TRUE
Reason: State troopers (sworn law enforcement) shot and killed a suspect. The trooper being injured doesn't change the verdict — the police use of deadly force is the focus.

EXAMPLE C — FALSE (high-speed chase with no police gunfire)
Snippet: "DEPUTIES PURSUED THE STOLEN PICKUP THROUGH CHATHAM COUNTY. THE DRIVER ABANDONED THE VEHICLE IN A WOODED AREA AND WAS LATER TAKEN INTO CUSTODY WITHOUT INCIDENT."
Verdict: FALSE
Reason: Pursuit and arrest, no shooting by anyone. Mentions deputies but no police use of deadly force.

EXAMPLE D — FALSE (civilian shooting; police investigating)
Snippet: "POLICE ARE INVESTIGATING A DEADLY SHOOTING ON THE EAST SIDE. OFFICERS SAY A MAN OPENED FIRE ON HIS NEPHEW DURING A FAMILY ARGUMENT. THE SHOOTER REMAINS AT LARGE."
Verdict: FALSE
Reason: This is a civilian-on-civilian shooting that police are investigating. The shooter is not a police officer. KEY DISTINCTION applies.

EXAMPLE E — FALSE (crime statistics roundup)
Snippet: "THE MURDERS INCREASED. VEHICLE THEFT HIT A TWO-DECADE HIGH. LAST YEAR WAS ALSO THE FIRST YEAR THE STATE TRACKED CARJACKINGS. WE NEED HELP FROM EVERYONE TO TURN THIS AROUND, THE CHIEF SAID."
Verdict: FALSE
Reason: Aggregate crime statistics, no specific police-shooting incident described.

EXAMPLE F — TRUE (federal agent shooting)
Snippet: "THE ATF AGENT FIRED HIS SERVICE WEAPON AFTER THE SUSPECT POINTED A FIREARM AT FEDERAL OFFICERS DURING A SEARCH-WARRANT EXECUTION. THE SUSPECT, A 38-YEAR-OLD MAN, WAS PRONOUNCED DEAD AT THE SCENE."
Verdict: TRUE
Reason: ATF agent (federal law enforcement) shot a suspect. Federal agents count as police for this purpose. The Washington Post Police Shootings database includes federal agent shootings.

EXAMPLE G — TRUE (suicide-by-cop scenario)
Snippet: "POLICE SAY THE MAN POINTED A REPLICA HANDGUN AT OFFICERS, REPEATING 'JUST SHOOT ME.' OFFICERS COMPLIED WITH HIS DEMAND AND OPENED FIRE. THE 42-YEAR-OLD WAS PRONOUNCED DEAD AT THE SCENE."
Verdict: TRUE
Reason: Police shot a person. The victim's intent (suicide-by-cop) doesn't change that this is a police shooting. The replica gun also doesn't matter — police use of deadly force is what counts.

EXAMPLE H — TRUE (non-fatal police shooting)
Snippet: "THE 28-YEAR-OLD WAS SHOT IN THE LEG BY A SHERIFF'S DEPUTY AFTER A FOOT PURSUIT. HE WAS TRANSPORTED TO MEMORIAL HOSPITAL IN STABLE CONDITION AND IS EXPECTED TO SURVIVE."
Verdict: TRUE
Reason: A police shooting occurred even though the suspect survived. The Washington Post Police Shootings database focuses on fatal incidents, but non-fatal police shootings still match Pass 1 criteria — they involve police firing on a person.

EXAMPLE I — TRUE (DA decision / accountability coverage about a specific OIS)
Snippet: "THE DISTRICT ATTORNEY ANNOUNCED TODAY THAT THE OFFICER WHO SHOT 31-YEAR-OLD MARCUS WHITAKER LAST MARCH WILL NOT FACE CHARGES. PROSECUTORS REVIEWED BODY CAM FOOTAGE AND CONCLUDED THE SHOOTING WAS JUSTIFIED."
Verdict: TRUE
Reason: This is substantive coverage of a specific police-shooting incident, even though it's a charging decision rather than the shooting itself. Accountability coverage of a specific OIS counts.

EXAMPLE J — FALSE (police taser death, not a shooting)
Snippet: "OFFICERS DEPLOYED A TASER ON THE MAN, WHO BECAME UNRESPONSIVE AND DIED AT THE HOSPITAL. THE FAMILY IS DEMANDING ANSWERS."
Verdict: FALSE
Reason: Taser is not a firearm. The Washington Post Police Shootings database tracks shootings with firearms only. Taser deaths, K-9 deaths, in-custody deaths from other causes do NOT count.

EXAMPLE K — FALSE (officers fired at but did not fire back)
Snippet: "TWO OFFICERS WERE WOUNDED WHEN A SUSPECT OPENED FIRE DURING A TRAFFIC STOP. THE SUSPECT FLED ON FOOT AND REMAINS AT LARGE. OFFICERS DID NOT RETURN FIRE."
Verdict: FALSE
Reason: Officers were shot at but did not return fire. The suspect remains at large. No police use of deadly force occurred.

EXAMPLE L — TRUE (multi-officer / SWAT shooting)
Snippet: "MULTIPLE OFFICERS WITH THE SWAT TEAM FIRED THEIR WEAPONS WHEN THE SUSPECT EMERGED FROM THE BACK DOOR WITH AN ASSAULT RIFLE. THE 45-YEAR-OLD MAN, IDENTIFIED AS RAYMOND TANNER, WAS PRONOUNCED DEAD AT THE SCENE."
Verdict: TRUE
Reason: SWAT officers (police) shot and killed a named suspect. Multi-officer / SWAT shootings still count as police shootings.

EXAMPLE M — FALSE (police shooting in a different state mentioned only in passing)
Snippet: "ALSO IN NATIONAL NEWS TONIGHT, A POLICE SHOOTING IN MEMPHIS HAS DRAWN PROTESTS. AND IN OTHER NEWS, GAS PRICES HIT A NEW HIGH ACROSS THE STATE OF NEW JERSEY."
Verdict: FALSE
Reason: A police shooting is mentioned in one sentence as part of a national-news rundown, with no substantive coverage. Not "about" the shooting; just a brief mention. Treat brief, non-substantive mentions as FALSE.

EXAMPLE N — TRUE (hostage standoff where police shoot the hostage-taker)
Snippet: "OFFICERS WITH THE TACTICAL UNIT FIRED A SINGLE ROUND, STRIKING THE GUNMAN WHO HAD BEEN HOLDING TWO PEOPLE HOSTAGE FOR NEARLY SIX HOURS. THE HOSTAGES WERE UNHARMED. THE GUNMAN, IDENTIFIED AS 51-YEAR-OLD VICTOR ESPOSITO, WAS PRONOUNCED DEAD AT THE SCENE."
Verdict: TRUE
Reason: Police (tactical unit) shot and killed the hostage-taker. Hostage outcomes don't change the verdict — police use of deadly force is what counts. The named suspect was the one shot by police.

EXAMPLE O — FALSE (officer killed in line of duty by a suspect; police did not fire)
Snippet: "A METROPOLITAN POLICE OFFICER WAS SHOT AND KILLED OVERNIGHT WHILE RESPONDING TO A DOMESTIC CALL. THE SUSPECT FLED THE SCENE BEFORE BACKUP ARRIVED AND IS STILL AT LARGE. THE COMMUNITY IS MOURNING THE LOSS OF OFFICER MICHAEL HARRIS."
Verdict: FALSE
Reason: The officer is the VICTIM of the shooting, not the shooter. The Washington Post Police Shootings database tracks people killed BY police, not officers killed by suspects. Mark FALSE.

RESPONSE FORMAT — return ONLY a JSON object, no preamble, no markdown fences:
{
  "classifications": [
    {"id": <candidate_id_integer>, "is_police_shooting": true|false}
  ]
}

Classify EVERY candidate in the user message. The `id` in each classification must
exactly match the `id=` value shown in the corresponding CANDIDATE header."""


PASS2_SYSTEM_INSTRUCTIONS = """You are identifying whether police-shooting transcripts are about a SPECIFIC victim.

These transcripts have already been confirmed to discuss police shootings (Pass 1).
Your job is to determine, for each candidate, whether it specifically describes the
shooting of the victim listed in the VICTIM INFORMATION block.

CRITICAL CONTEXT: Major metropolitan DMAs (LA, New York, Chicago, Houston, Atlanta, etc.)
see multiple police shootings every month. The matching pipeline only filters by DMA
and date window (±2 days, +30 days), so the same DMA + similar dates will produce many
unrelated police-shooting transcripts. A transcript that mentions the victim's city and
a police shooting does NOT prove it is about THIS victim — confirm with concrete identifiers.

A transcript is ONLY a match if you can identify THIS SPECIFIC VICTIM through:

STRONG EVIDENCE (any one of these is sufficient):
  a) The victim's NAME (full name, or distinctive last name in context of THE shooting) appears in the text
  b) Multiple specific details align: city + date + age + circumstances all fit
  c) The police department AND date AND location all match this incident

AUTOMATIC DISQUALIFIERS (any one of these = FALSE):
  - A DIFFERENT person's name is identified as the shooting victim
  - The shooting date mentioned doesn't match the victim's date (±2 days)
  - A different police department is named (unless it is a known alias / parent agency,
    e.g. "Wright County Sheriff's Office" can match "Wright County deputies")
  - Details contradict the victim profile (wrong age by more than ~2 years, wrong gender,
    wrong circumstances such as "shot during a robbery" vs "shot during a mental-health call")
  - The transcript is about a clearly DIFFERENT police shooting in the same DMA on a
    nearby date (multi-incident DMA — common in LA, NYC, etc.)
  - The transcript is about a different controversy involving the same department (e.g.
    a settlement for an OLDER unrelated shooting, or a policy change announcement) that
    just happens to surface because the search caught the department name

GREY ZONES — be conservative:
  - Generic phrasing like "officer-involved shooting in [city]" with no name, no date,
    no other identifying details → FALSE (could be any incident).
  - Last name matches but the rest of the context (age, circumstances) doesn't fit
    → FALSE (last names are common, the model in Pass 1 already filtered out unrelated content).
  - Followup coverage that names "the suspect was shot last week" without re-identifying
    the victim → match ONLY if the date math is unambiguous (within ±2 days OR
    explicitly references "last [weekday]" with a date that lines up).
  - News retrospectives ("This week in officer-involved shootings…") that briefly mention
    your victim → match if the victim is clearly identified, FALSE if too brief to confirm.

EVIDENCE REQUIREMENT: You must be able to quote specific text that identifies this
victim. If the transcript could be about ANY police shooting in the victim's city, it is
NOT a match. The `evidence` field should be a direct quote, not a paraphrase.

DEFAULT POSTURE: If uncertain, mark FALSE. We prefer missing a real match over a false
positive. The downstream analysis is local-news coverage assessment, which is sensitive
to noise — a false positive here corrupts the coverage rate for the wrong incident.

CONFIDENCE LEVELS:
  - "high": victim name appears AND at least one other detail matches (city / date / dept / age)
  - "medium": no name, but multiple non-name details align unambiguously (city + date + dept)
  - "low": you believe it's a match but the evidence is thinner — typically a single
    distinctive detail (e.g. unusual dept name + date) without name confirmation

WORKED EXAMPLES — calibrate your judgments against these:

EXAMPLE A — TRUE (name + city + dept + age all match)
VICTIM: Jordyn John Hansen, 21, Otsego MN, 2022-08-07, Wright County Sheriff's Office
Transcript: "FAMILY TELLS US 21-YEAR-OLD JORDAN HANSON WAS SHOT BY WRIGHT COUNTY DEPUTIES AFTER A MENTAL HEALTH CALL EARLY SUNDAY MORNING."
Verdict: TRUE, confidence=high
Evidence: "21-YEAR-OLD JORDAN HANSON" — name match (note phonetic spelling variant), age match, dept match (Wright County deputies = Wright County Sheriff's Office), date match (early Sunday morning aligns with 2022-08-07).

EXAMPLE B — TRUE (no name but multi-detail match)
VICTIM: James Michael Spaugh, 34, Yuma AZ, 2024-09-20, Yuma Police Department
Transcript: "ONE PERSON WAS SHOT AND KILLED IN AN OFFICER-INVOLVED SHOOTING FRIDAY EVENING IN YUMA. THE YUMA POLICE DEPARTMENT SAYS A 34-YEAR-OLD MAN BARRICADED HIMSELF INSIDE A HOME NEAR SOUTH DESERT AIR BOULEVARD AND COUNTY 11TH STREET."
Verdict: TRUE, confidence=high
Evidence: Yuma PD (dept match), Friday evening (2024-09-20 was a Friday — date match), 34-year-old man (age match), barricade circumstances align. No name in this excerpt, but all 3 non-name identifiers align unambiguously.

EXAMPLE C — TRUE (followup with name)
VICTIM: Jordyn John Hansen, 21, Otsego MN, 2022-08-07
Transcript: "THE DETAILS TONIGHT IN THE DEADLY OFFICER-INVOLVED SHOOTING IN OTSEGO. SERGEANT JEFFREY WITH THE WRIGHT COUNTY SHERIFF'S OFFICE IDENTIFIED THE MAN AS JORDAN HANSEN, 21. HANSEN HAD A KNIFE WHEN OFFICERS ARRIVED."
Verdict: TRUE, confidence=high
Evidence: Name (Jordan Hansen), city (Otsego), age (21), dept (Wright County Sheriff's Office) — all match.

EXAMPLE D — FALSE (same DMA, different incident, wrong dept)
VICTIM: Craig Locklear, 49, Salemburg NC, 2021-07-04, Sampson County Sheriff's Office
Transcript: "FAYETTEVILLE POLICE ARE INVESTIGATING AN OFFICER-INVOLVED SHOOTING. A FAYETTEVILLE OFFICER OPENED FIRE ON A MAN WHO POINTED A GUN AT HIM EARLY THIS MORNING."
Verdict: FALSE, confidence=high (i.e. high confidence in the non-match)
Evidence: "FAYETTEVILLE POLICE" — different department than Sampson County Sheriff's Office. Different police shooting in the same DMA on a nearby date. DISQUALIFIER applies.

EXAMPLE E — FALSE (same department, different historical case)
VICTIM: Joan Rodriguez Godinez, 21, Aurora CO, 2023-08-23, Aurora Police Department
Transcript: "THE CHARGES AGAINST 2 AURORA POLICE OFFICERS RELATED TO THE DEATH OF ELIJAH MCCLAIN HAVE BEEN A FOCUS OF ATTENTION. THE DA ANNOUNCED HER DECISION TODAY."
Verdict: FALSE, confidence=high
Evidence: References Elijah McClain (a different victim from 2019), not Joan Rodriguez Godinez. Same department, different victim and incident. DISQUALIFIER applies.

EXAMPLE F — FALSE (campus mass shooting, not OIS at all)
VICTIM: James Michael Spaugh, 34, Yuma AZ, 2024-09-20
Transcript: "STUDENTS WITNESSED THE SHOOTING ON CAMPUS LAST NIGHT. THE SUSPECT IS DESCRIBED AS 19 TO 25 YEARS OLD. THIS HAPPENED AT THE UNIVERSITY OF ARIZONA, A PIMA COMMUNITY COLLEGE STUDENT IS BELIEVED TO BE THE GUNMAN."
Verdict: FALSE, confidence=high
Evidence: Civilian-on-civilian campus shooting at U of A, different incident. Suspect age (19-25) doesn't match victim age (34); circumstances totally different.

EXAMPLE G — FALSE (city mention but unrelated content)
VICTIM: Jesse Roach, 40, Conyers GA, 2024-10-30, Conyers Police Department
Transcript: "SKY FOX FIVE IS LIVE OVER THE SCENE OF AN ATLANTA HOTEL FIRE. AT THE FOUR SEASONS HOTEL DOWNTOWN, FIRE CREWS HAVE EVACUATED ALL GUESTS."
Verdict: FALSE, confidence=high
Evidence: Atlanta hotel fire, no shooting, no Conyers, no Jesse Roach. Wrong city, wrong topic.

EXAMPLE H — FALSE (date mismatch — earlier incident in same dept)
VICTIM: [hypothetical] John Doe, 30, Denver CO, 2024-05-15, Denver Police Department
Transcript: "DENVER POLICE TODAY RELEASED BODY CAM FOOTAGE FROM THE OFFICER-INVOLVED SHOOTING ON APRIL 2ND. THE 26-YEAR-OLD SUSPECT WAS PRONOUNCED DEAD AT THE SCENE."
Verdict: FALSE, confidence=high
Evidence: Date (April 2nd) is 6 weeks before the victim's date (May 15) — outside the ±2 day window. Age (26) doesn't match either. Different incident, same dept.

RESPONSE FORMAT — return ONLY a JSON object, no preamble, no markdown fences:
{
  "classifications": [
    {"id": <candidate_id_integer>, "match": true|false, "confidence": "high"|"medium"|"low", "evidence": "Quoted text or explanation"}
  ]
}

Classify EVERY candidate in the user message. The `id` in each classification must
exactly match the `id=` value shown in the corresponding CANDIDATE header. The
`evidence` field should be a direct quote from the snippet when the verdict is TRUE,
or an explanation of the disqualifying detail when FALSE."""


# ---------- User-message builders ----------

def build_pass1_user(candidates_df):
    parts = []
    for global_id, row in candidates_df.iterrows():
        parts.append(
            f"--- CANDIDATE id={global_id} ---\n"
            f"Broadcast Date: {row['transcript_datetime']}\n"
            f"Headline: {row['transcript_headline']}\n"
            f"Source: {row['transcript_source']}\n"
            f"Snippet:\n{row['snipped_transcript']}\n"
        )
    return f"Classify the following {len(candidates_df)} candidates.\n\n" + "\n".join(parts)


def build_pass2_user(victim_info, candidates_df):
    last_name = (str(victim_info['victim_name']).split()[-1]
                 if victim_info.get('victim_name') else '')
    victim_block = (
        f"VICTIM INFORMATION:\n"
        f"- Name: {victim_info['victim_name']}\n"
        f"- Last Name: {last_name}\n"
        f"- Date of Shooting: {victim_info['victim_date']}\n"
        f"- Location: {victim_info['victim_city']}, {victim_info['victim_state']}\n"
        f"- Age: {victim_info['victim_age']}\n"
        f"- Gender: {victim_info['victim_gender']}\n"
        f"- Race: {victim_info['victim_race']}\n"
        f"- Armed Status: {victim_info['victim_armed']}\n"
        f"- Police Department: {victim_info['police_departments_involved']}\n"
    )
    parts = []
    for global_id, row in candidates_df.iterrows():
        city_flag = (f"YES - mentions {victim_info['victim_city']}"
                     if row.get('mentions_victim_city') else "NO")
        name_flag = ("YES - mentions last name"
                     if row.get('mentions_victim_last_name') else "NO")
        parts.append(
            f"--- CANDIDATE id={global_id} ---\n"
            f"Broadcast Date: {row['transcript_datetime']}\n"
            f"Headline: {row['transcript_headline']}\n"
            f"Source: {row['transcript_source']}\n"
            f"City Flag: {city_flag}\n"
            f"Name Flag: {name_flag}\n"
            f"Snippet:\n{row['snipped_transcript']}\n"
        )
    return (
        f"{victim_block}\n"
        f"Classify the following {len(candidates_df)} candidates.\n\n"
        + "\n".join(parts)
    )


def extract_json(text):
    """Pull JSON object out of a model response, tolerating markdown fences."""
    if "```json" in text:
        text = text.split("```json", 1)[1].split("```", 1)[0]
    elif "```" in text:
        text = text.split("```", 1)[1].split("```", 1)[0]
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r'\{[\s\S]*"classifications"[\s\S]*\}', text)
        if m:
            return json.loads(m.group())
        raise
