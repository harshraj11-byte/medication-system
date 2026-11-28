"""Verified government scheme catalogue for the resident portal.

Every entry below was checked against official sources on 28 November 2026:

* NSAP / IGNOAPS / Annapurna - nsap.nic.in FAQ and Ministry of Rural Development
  replies in Parliament (PIB and Lok Sabha annexures).
* AVYAY and Rashtriya Vayoshri Yojana - socialjustice.gov.in scheme page and the
  AVYAY / RVY guideline documents.
* AB PM-JAY and Ayushman Vay Vandana - pmjay.gov.in, nha.gov.in and PIB releases
  dated 11 September 2024 and 29 October 2026.
* Senior Citizens' Savings Scheme - National Savings Institute rate table and the
  Ministry of Finance quarterly rate memorandum (8.2% for Oct-Dec 2026).
* Karnataka social security pensions, senior citizen card and Seva Sindhu services -
  khajane.karnataka.gov.in, revenue.karnataka.gov.in and sevasindhu.karnataka.gov.in.

Amounts and eligibility rules are the published ones at that date. The sync helper
only inserts schemes that are missing, so an administrator's edits and verification
dates are never overwritten by a restart.
"""
from datetime import date

VERIFIED_ON = date(2026, 11, 28)

SCHEME_SEED = [
    {
        "slug": "ignoaps",
        "name": "Indira Gandhi National Old Age Pension Scheme (IGNOAPS)",
        "department": "Ministry of Rural Development — National Social Assistance Programme (NSAP)",
        "category": "pension",
        "level": "central",
        "applies_to_state": None,
        "summary": (
            "A monthly pension from the Central Government for people aged 60 and above "
            "who belong to Below Poverty Line households."
        ),
        "purpose": (
            "To give a basic, regular income to the poorest elderly citizens so that they "
            "can meet day-to-day needs with dignity. It is one of the five sub-schemes of "
            "the National Social Assistance Programme."
        ),
        "eligibility": (
            "The applicant must be 60 years of age or above and must belong to a household "
            "living below the poverty line according to the criteria prescribed by the "
            "Government of India. Applications are verified by the local revenue or "
            "panchayat authority and included in the State/UT beneficiary list. States and "
            "Union Territories may add their own conditions and may pay an extra top-up "
            "from state funds."
        ),
        "min_age": 60,
        "max_age": None,
        "max_annual_income": None,
        "income_note": "Below Poverty Line household as certified by the State/UT",
        "requires_no_pension": False,
        "requires_disability": False,
        "benefits": (
            "Central assistance of ₹200 per month for beneficiaries aged 60–79 years and "
            "₹500 per month from the age of 80 years. Many States and Union Territories add "
            "a top-up amount from their own budget, so the amount actually credited can be "
            "higher. Payment is made through the beneficiary's bank or post office account."
        ),
        "benefit_amount": "₹200 per month (60–79 years) · ₹500 per month (80+ years) from the Centre",
        "required_documents": [
            "Aadhaar card",
            "Age proof (birth certificate, school record or voter ID)",
            "BPL card / ration card",
            "Bank or post office account passbook",
            "Passport-size photograph",
            "Residence certificate",
            "Income certificate, where the State asks for one",
        ],
        "application_steps": (
            "1. Collect the NSAP old age pension form from the Gram Panchayat, municipal "
            "ward office, Block Development Office or the State's online portal.\n"
            "2. Attach the documents listed above and submit the form to the local authority.\n"
            "3. The village or ward level committee verifies the household details and the "
            "list is approved by the sanctioning authority.\n"
            "4. Pension is credited to the bank or post office account every month after "
            "sanction.\n"
            "You can follow the programme information at nsap.nic.in; the State/UT decides "
            "the local office and the beneficiary list."
        ),
        "official_url": "https://nsap.nic.in/",
        "helpline": "District Rural Development Agency or the local Block Development Office",
        "verified_source": "nsap.nic.in FAQ; Ministry of Rural Development replies in Parliament (2026)",
        "last_verified_on": VERIFIED_ON,
        "is_active": True,
    },
    {
        "slug": "annapurna",
        "name": "Annapurna Scheme",
        "department": "Ministry of Rural Development — National Social Assistance Programme (NSAP)",
        "category": "food",
        "level": "central",
        "applies_to_state": None,
        "summary": (
            "Free food grain every month for senior citizens who are eligible for an old age "
            "pension but are not receiving one."
        ),
        "purpose": (
            "To protect elderly people who slipped through the old age pension net from "
            "hunger, by guaranteeing a monthly ration of food grain at no cost."
        ),
        "eligibility": (
            "The scheme is meant for a senior citizen who is otherwise eligible for the old "
            "age pension under IGNOAPS but is not receiving pension from any source, and who "
            "is destitute — with little or no regular means of subsistence. The original 2000 "
            "guidelines used 65 years as the age; the scheme now follows old age pension "
            "eligibility and the State/UT applies its own age limit and verification. A "
            "person already drawing an old age pension is not eligible."
        ),
        "min_age": 60,
        "max_age": None,
        "max_annual_income": None,
        "income_note": "Destitute, with little or no regular income (verified by the State/UT)",
        "requires_no_pension": True,
        "requires_disability": False,
        "benefits": (
            "10 kg of free food grain (rice or wheat, whichever the State distributes) per "
            "beneficiary per month. Nothing is charged for the grain. Allocation depends on "
            "the State/UT ceiling for the scheme, so not every eligible person is guaranteed "
            "a slot."
        ),
        "benefit_amount": "10 kg free food grain per month",
        "required_documents": [
            "Aadhaar card",
            "Age proof",
            "BPL card / ration card",
            "Proof of not receiving any old age pension",
            "Residence certificate",
            "Bank or post office account details, where the State records them",
        ],
        "application_steps": (
            "1. Apply at the Gram Panchayat, municipal ward office or the State's social "
            "welfare office; some States accept applications through their online portal.\n"
            "2. The local authority checks age, destitution and that no pension is being "
            "received.\n"
            "3. The approved beneficiary collects the food grain from the designated fair "
            "price shop or receives it through the State's distribution system.\n"
            "Programme details are published at nsap.nic.in."
        ),
        "official_url": "https://nsap.nic.in/",
        "helpline": "Local Gram Panchayat / Block Development Office",
        "verified_source": "PIB note on NSAP (2025-26); Ministry of Rural Development NSAP guidelines",
        "last_verified_on": VERIFIED_ON,
        "is_active": True,
    },
    {
        "slug": "ayushman-bharat-pmjay",
        "name": "Ayushman Bharat — Pradhan Mantri Jan Arogya Yojana (AB PM-JAY)",
        "department": "National Health Authority, Ministry of Health and Family Welfare",
        "category": "healthcare",
        "level": "central",
        "applies_to_state": None,
        "summary": (
            "Cashless hospital cover of up to ₹5 lakh per family per year for secondary and "
            "tertiary care at empanelled hospitals."
        ),
        "purpose": (
            "To protect poor and vulnerable families from catastrophic medical costs by paying "
            "for hospital treatment directly, so the family does not have to borrow or sell "
            "assets for care."
        ),
        "eligibility": (
            "Families identified through the Socio-Economic Caste Census 2011 deprivation and "
            "occupational criteria (rural and urban), plus families covered under the earlier "
            "Rashtriya Swasthya Bima Yojana. Several States have widened the list or merged "
            "PM-JAY with their own state scheme, so the local rule may be broader. There is no "
            "age limit, no premium and pre-existing conditions are covered from day one. "
            "Separately, every citizen aged 70 or above is covered irrespective of income "
            "through the Ayushman Vay Vandana card."
        ),
        "min_age": None,
        "max_age": None,
        "max_annual_income": None,
        "income_note": "Based on SECC 2011 deprivation criteria, not a fixed income figure",
        "requires_no_pension": False,
        "requires_disability": False,
        "benefits": (
            "Up to ₹5 lakh per family per year on a family floater basis, covering hospital "
            "stay, surgery, medicines, diagnostics and follow-up care tied to the admission. "
            "Treatment is cashless at empanelled public and private hospitals for the listed "
            "packages, and the beneficiary should not be asked to pay for a covered procedure."
        ),
        "benefit_amount": "Up to ₹5,00,000 per family per year",
        "required_documents": [
            "Aadhaar card",
            "Ration card or family entitlement record",
            "Ayushman card / PM-JAY beneficiary ID, if already issued",
            "Mobile number for OTP verification",
        ],
        "application_steps": (
            "1. Check whether the family is on the beneficiary list at beneficiary.nha.gov.in "
            "or with the Ayushman Mitra desk at an empanelled hospital.\n"
            "2. Complete e-KYC with Aadhaar at a Common Service Centre, the hospital desk or "
            "on the Ayushman app.\n"
            "3. Collect the Ayushman card and carry it, with Aadhaar, for hospital admission.\n"
            "4. Show the card at the hospital's Ayushman Mitra desk so treatment is authorised "
            "as cashless."
        ),
        "official_url": "https://pmjay.gov.in/",
        "helpline": "PM-JAY national helpline 14555",
        "verified_source": "pmjay.gov.in; nha.gov.in; PIB releases on AB PM-JAY",
        "last_verified_on": VERIFIED_ON,
        "is_active": True,
    },
    {
        "slug": "ayushman-vay-vandana",
        "name": "Ayushman Vay Vandana Card (AB PM-JAY for citizens aged 70+)",
        "department": "National Health Authority, Ministry of Health and Family Welfare",
        "category": "healthcare",
        "level": "central",
        "applies_to_state": None,
        "summary": (
            "Free hospital cover of up to ₹5 lakh a year for every Indian citizen aged 70 or "
            "above, whatever their income."
        ),
        "purpose": (
            "To extend health cover to all senior citizens aged 70 and above without any "
            "income, caste or BPL condition, because age alone makes them vulnerable to high "
            "hospital bills."
        ),
        "eligibility": (
            "Every Indian citizen aged 70 years or above, verified through Aadhaar. There is "
            "no income cap, no BPL requirement and no premium. Senior citizens in a family "
            "that already has PM-JAY get an additional top-up cover of up to ₹5 lakh a year "
            "for themselves, but they must still complete a fresh enrolment for the Vay "
            "Vandana card. People who already hold CGHS, ECHS or CAPF cover must choose "
            "between that cover and this scheme; private health insurance does not disqualify "
            "them."
        ),
        "min_age": 70,
        "max_age": None,
        "max_annual_income": None,
        "income_note": "No income limit applies",
        "requires_no_pension": False,
        "requires_disability": False,
        "benefits": (
            "Up to ₹5 lakh per family per year for secondary and tertiary hospitalisation, "
            "cashless at PM-JAY empanelled hospitals. For a family already covered by PM-JAY, "
            "the 70+ member gets an extra cover of up to ₹5 lakh a year, separate from the "
            "household's existing cover. Routine outpatient visits are not covered."
        ),
        "benefit_amount": "Up to ₹5,00,000 per family per year",
        "required_documents": [
            "Aadhaar card",
            "Mobile number for OTP verification",
            "Existing Ayushman card, if the family already has one",
        ],
        "application_steps": (
            "1. Open beneficiary.nha.gov.in or the Ayushman app and choose the Ayushman Vay "
            "Vandana enrolment for a 70+ citizen.\n"
            "2. Complete Aadhaar e-KYC and, where the family already has a PM-JAY card, link "
            "the new card to the existing family.\n"
            "3. Alternatively visit a Common Service Centre or the Ayushman Mitra desk at an "
            "empanelled hospital.\n"
            "4. Download or collect the card and carry it with Aadhaar for admission."
        ),
        "official_url": "https://beneficiary.nha.gov.in/",
        "helpline": "PM-JAY national helpline 14555",
        "verified_source": "PIB releases 11 Sep 2024 and 29 Oct 2026; nha.gov.in",
        "last_verified_on": VERIFIED_ON,
        "is_active": True,
    },
    {
        "slug": "rashtriya-vayoshri-yojana",
        "name": "Rashtriya Vayoshri Yojana (RVY)",
        "department": (
            "Department of Social Justice and Empowerment, Ministry of Social Justice and "
            "Empowerment — implemented by ALIMCO"
        ),
        "category": "assistive",
        "level": "central",
        "applies_to_state": None,
        "summary": (
            "Free physical aids and assisted-living devices for senior citizens with "
            "age-related disabilities from BPL or low-income households."
        ),
        "purpose": (
            "To restore near-normal bodily function and independence for elderly people who "
            "cannot afford walking aids, hearing aids, spectacles, dentures or similar "
            "devices."
        ),
        "eligibility": (
            "A senior citizen of India aged 60 years or above, with an Aadhaar card or "
            "Aadhaar enrolment acknowledgement, who has an age-related disability or "
            "infirmity and belongs either to a BPL household or to a household with monthly "
            "income of not more than ₹15,000. Eligibility is certified by the district "
            "authority, a BPL ration card or proof of receiving an old age pension."
        ),
        "min_age": 60,
        "max_age": None,
        "max_annual_income": 180000,
        "income_note": "BPL household, or monthly income up to ₹15,000 (about ₹1.8 lakh a year)",
        "requires_no_pension": False,
        "requires_disability": True,
        "benefits": (
            "Assistive devices are distributed free of cost, depending on the assessment, and "
            "may include walking sticks, walkers, wheelchairs, hearing aids, spectacles, "
            "dentures, artificial limbs, elbow crutches and similar aids. Devices are given "
            "through ALIMCO assessment and distribution camps held with the district "
            "administration."
        ),
        "benefit_amount": "Free assistive devices (value depends on the assessment)",
        "required_documents": [
            "Aadhaar card",
            "Age proof",
            "BPL card, or income certificate showing monthly income up to ₹15,000",
            "Disability / medical certificate, where applicable",
            "Passport-size photograph",
        ],
        "application_steps": (
            "1. Contact the District Social Welfare Office or the office of the senior "
            "citizen cell to ask when the next ALIMCO assessment camp is scheduled.\n"
            "2. Register with Aadhaar and the documents listed above.\n"
            "3. Attend the assessment camp so the required device can be measured and "
            "prescribed.\n"
            "4. Collect the device at the distribution camp; repair and replacement follow "
            "the scheme's rules.\n"
            "Scheme details are published by the Department of Social Justice and "
            "Empowerment at socialjustice.gov.in."
        ),
        "official_url": "https://socialjustice.gov.in/schemes/43",
        "helpline": "District Social Welfare Office; ALIMCO regional office",
        "verified_source": "socialjustice.gov.in AVYAY page; RVY guidelines; Parliament reply 2026",
        "last_verified_on": VERIFIED_ON,
        "is_active": True,
    },
    {
        "slug": "avyay",
        "name": "Atal Vayo Abhyuday Yojana (AVYAY)",
        "department": "Department of Social Justice and Empowerment, Ministry of Social Justice and Empowerment",
        "category": "welfare",
        "level": "central",
        "applies_to_state": None,
        "summary": (
            "The Centre's umbrella programme for senior citizens: care homes and day care, "
            "assistive devices, volunteering, start-up support and the Elderline helpline."
        ),
        "purpose": (
            "To improve the quality of life of senior citizens, especially indigent elders, by "
            "supporting shelter, food, medical care, day care, active ageing and grievance "
            "support across the country."
        ),
        "eligibility": (
            "The umbrella scheme covers several components with different beneficiaries. "
            "Senior citizens aged 60 and above are the focus; the Integrated Programme for "
            "Senior Citizens supports eligible senior citizen homes and day care centres run "
            "by NGOs and local bodies, while Rashtriya Vayoshri Yojana supports BPL or "
            "low-income elders with age-related disabilities. Beneficiaries generally need "
            "Aadhaar or an accepted identity document and, for BPL components, a BPL card or "
            "old age pension proof."
        ),
        "min_age": 60,
        "max_age": None,
        "max_annual_income": None,
        "income_note": "Depends on the component; BPL proof is needed for some components",
        "requires_no_pension": False,
        "requires_disability": False,
        "benefits": (
            "Support for senior citizen homes and day care centres (shelter, food, medical "
            "care, recreation), free assistive devices under Rashtriya Vayoshri Yojana, "
            "opportunities for productive engagement and volunteering, support for "
            "ageing-focused start-ups, and information and grievance support through "
            "Elderline 14567."
        ),
        "benefit_amount": "Varies by component; Elderline 14567 is free to call",
        "required_documents": [
            "Aadhaar card or accepted identity document",
            "Age proof",
            "BPL card or old age pension proof, for BPL components",
            "Residence proof",
            "Details of the senior citizen home or day care centre, for institutional support",
        ],
        "application_steps": (
            "1. Identify the component that fits the need (day care, home support, assistive "
            "devices, volunteering).\n"
            "2. For institutional support, the NGO or local body running the senior citizen "
            "home applies to the State Social Welfare Department with its registration and "
            "project details.\n"
            "3. For individual support such as devices, contact the District Social Welfare "
            "Office.\n"
            "4. Call Elderline 14567 for guidance, or read the scheme page at "
            "socialjustice.gov.in."
        ),
        "official_url": "https://socialjustice.gov.in/schemes/43",
        "helpline": "Elderline 14567 (national helpline for senior citizens)",
        "verified_source": "socialjustice.gov.in AVYAY page; AVYAY guidelines (2021, as amended)",
        "last_verified_on": VERIFIED_ON,
        "is_active": True,
    },
    {
        "slug": "senior-citizens-savings-scheme",
        "name": "Senior Citizens' Savings Scheme (SCSS)",
        "department": "Department of Economic Affairs (Savings Schemes), Government of India — operated by post offices and authorised banks",
        "category": "financial",
        "level": "central",
        "applies_to_state": None,
        "summary": (
            "A government-backed savings account for people aged 60 and above that pays "
            "interest every quarter on a lump-sum deposit of up to ₹30 lakh."
        ),
        "purpose": (
            "To give retirees a safe, fixed-return home for their savings with a regular "
            "quarterly income, without market risk."
        ),
        "eligibility": (
            "An individual who has attained 60 years on the date of opening the account. "
            "People aged 55 to 60 who retired on superannuation, voluntary retirement or "
            "special voluntary retirement may open an account within one month of receiving "
            "retirement benefits, subject to the rules, and retired defence personnel may "
            "qualify from age 50. An account can be opened singly or jointly with a spouse "
            "who is also eligible. Non-resident Indians and Hindu Undivided Families cannot "
            "open an account."
        ),
        "min_age": 60,
        "max_age": None,
        "max_annual_income": None,
        "income_note": "No income limit applies",
        "requires_no_pension": False,
        "requires_disability": False,
        "benefits": (
            "Interest is paid every quarter on the first working day of April, July, October "
            "and January. The rate for an account opened in a quarter stays fixed for its "
            "five-year term; the notified rate for the October–December 2026 quarter is 8.2% "
            "a year, unchanged since April 2023. The deposit can range from ₹1,000 to ₹30 "
            "lakh (in multiples of ₹1,000), and the account can be extended once for three "
            "more years. Interest is taxable; deposits qualify for Section 80C and interest "
            "up to ₹50,000 for Section 80TTB under the old tax regime."
        ),
        "benefit_amount": "8.2% a year for Oct–Dec 2026 (paid quarterly) · deposit ₹1,000 to ₹30 lakh",
        "required_documents": [
            "Aadhaar card",
            "PAN card",
            "Age proof (passport, birth certificate, voter ID or senior citizen card)",
            "Retirement proof, for applicants aged 55–60",
            "Passport-size photographs",
            "Address proof",
            "Cheque or deposit for the amount being invested",
        ],
        "application_steps": (
            "1. Visit any post office or an authorised bank branch that offers the scheme.\n"
            "2. Fill the SCSS account opening form (Form-1) and complete KYC with Aadhaar and "
            "PAN.\n"
            "3. Deposit the amount; the account is opened the same day and the passbook is "
            "issued.\n"
            "4. Interest is credited to the linked savings account each quarter. Premature "
            "closure follows the scheme's penalty rules.\n"
            "Current rates are published by the National Savings Institute and India Post."
        ),
        "official_url": "https://www.indiapost.gov.in/banking-services/savings",
        "helpline": "Your post office or bank branch; National Savings Institute for rate notices",
        "verified_source": "National Savings Institute rate table; Ministry of Finance rate memorandum, 30 Sep 2026",
        "last_verified_on": VERIFIED_ON,
        "is_active": True,
    },
    {
        "slug": "karnataka-old-age-pension",
        "name": "Karnataka Old Age Pension (State Social Security Pension)",
        "department": "Revenue Department — Directorate of Social Security and Pensions, Government of Karnataka",
        "category": "pension",
        "level": "state",
        "applies_to_state": "Karnataka",
        "summary": (
            "Karnataka's monthly old age pension for eligible senior citizens, paid through the "
            "state social security pension system."
        ),
        "purpose": (
            "To give a monthly income to elderly residents of Karnataka who have little or no "
            "means of support, supplementing the Central Government's old age pension where "
            "that applies."
        ),
        "eligibility": (
            "A resident of Karnataka aged 60 or above from an economically weaker household, "
            "verified by the Revenue authorities (Tahsildar) before sanction. The State applies "
            "income and asset limits and a family/eligibility check. The pension is paid "
            "through the bank or post office account by Direct Benefit Transfer."
        ),
        "min_age": 60,
        "max_age": None,
        "max_annual_income": None,
        "income_note": "State income and asset limits apply; verified by the Revenue Department",
        "requires_no_pension": False,
        "requires_disability": False,
        "benefits": (
            "The state pension rates published by the Karnataka Treasury Department are ₹600 "
            "per month for ages 60–64, and ₹1,200 per month for ages 65 and above (with a "
            "similar rate for 80+). Where the beneficiary is also eligible under IGNOAPS, the "
            "Central share is added. Rates are revised by the State from time to time, so "
            "confirm the current amount when applying."
        ),
        "benefit_amount": "₹600 per month (60–64) · ₹1,200 per month (65+) as published by the State",
        "required_documents": [
            "Aadhaar card",
            "Ration card",
            "Voter ID (EPIC) or other ID proof",
            "Age certificate",
            "Residence certificate",
            "Bank passbook (Aadhaar-linked account)",
            "Passport-size photograph",
            "Income certificate, where asked",
        ],
        "application_steps": (
            "1. Apply online through Seva Sindhu, or at a Grama One, Bapuji Seva Kendra or "
            "Karnataka One centre.\n"
            "2. Attach the documents listed above and submit the application.\n"
            "3. The Tahsildar / Revenue Inspector verifies residence, age and income, and the "
            "pension is sanctioned in the state pension system.\n"
            "4. The amount is credited monthly by DBT to the linked bank account.\n"
            "Track the service at sevasindhu.karnataka.gov.in."
        ),
        "official_url": "https://sevasindhu.karnataka.gov.in/",
        "helpline": "Grama One / Karnataka One centre; Tahsildar office",
        "verified_source": "khajane.karnataka.gov.in social security pension table; Seva Sindhu service list",
        "last_verified_on": VERIFIED_ON,
        "is_active": True,
    },
    {
        "slug": "sandhya-suraksha-yojane",
        "name": "Sandhya Suraksha Yojane (Karnataka)",
        "department": "Revenue Department — Directorate of Social Security and Pensions, Government of Karnataka",
        "category": "pension",
        "level": "state",
        "applies_to_state": "Karnataka",
        "summary": (
            "A Karnataka pension for residents aged 65 and above who are economically weak and "
            "are not receiving any other pension."
        ),
        "purpose": (
            "To support elderly people in Karnataka who have no other pension or regular "
            "income, so that they can meet basic living costs."
        ),
        "eligibility": (
            "A Karnataka resident aged 65 years or above who is economically weak and is not "
            "already receiving an old age pension, destitute widow pension or disability "
            "pension from the State or the Centre. The State applies income and asset limits, "
            "and the Revenue authorities verify the details before sanction."
        ),
        "min_age": 65,
        "max_age": None,
        "max_annual_income": None,
        "income_note": "State income and asset limits apply; verified by the Revenue Department",
        "requires_no_pension": True,
        "requires_disability": False,
        "benefits": (
            "A monthly pension paid by Direct Benefit Transfer to the beneficiary's bank or "
            "post office account. The rate published by the Karnataka Treasury Department is "
            "₹1,000 per month; the State has revised social security pension rates from time "
            "to time, so confirm the current amount at the time of application."
        ),
        "benefit_amount": "₹1,000 per month (state rate; confirm the current amount when applying)",
        "required_documents": [
            "Aadhaar card",
            "Age proof",
            "Income certificate",
            "Residence certificate",
            "Ration card",
            "Bank passbook (Aadhaar-linked account)",
            "Passport-size photograph",
        ],
        "application_steps": (
            "1. Apply through the Seva Sindhu portal (Sandhya Suraksha Yojane service) or at a "
            "Grama One / Karnataka One centre.\n"
            "2. Submit the documents listed above with the application.\n"
            "3. The Revenue Inspector and Tahsildar verify age, residence, income and that no "
            "other pension is being drawn.\n"
            "4. After sanction, the pension is credited every month by DBT.\n"
            "The service description and document list are published on Seva Sindhu."
        ),
        "official_url": "https://sevasindhuservices.karnataka.gov.in/getServiceDesc.html?serviceId=3040016",
        "helpline": "Grama One / Karnataka One centre; Tahsildar office",
        "verified_source": "sevasindhuservices.karnataka.gov.in service description; khajane.karnataka.gov.in",
        "last_verified_on": VERIFIED_ON,
        "is_active": True,
    },
    {
        "slug": "karnataka-senior-citizen-card",
        "name": "Karnataka Senior Citizen Card",
        "department": "Department for the Empowerment of Differently Abled and Senior Citizens, Government of Karnataka",
        "category": "welfare",
        "level": "state",
        "applies_to_state": "Karnataka",
        "summary": (
            "A state identity card for Karnataka residents aged 60 and above, issued through "
            "Seva Sindhu."
        ),
        "purpose": (
            "To give senior citizens in Karnataka a recognised age identity so that they can "
            "use the facilities, concessions and priority arrangements the State notifies for "
            "senior citizens."
        ),
        "eligibility": (
            "The applicant must be at least 60 years of age and a resident of Karnataka. "
            "There is no application fee; a small service charge applies when the application "
            "is filed at a Grama One, Bapuji Seva Kendra or Karnataka One centre. The card is "
            "normally issued within about three weeks."
        ),
        "min_age": 60,
        "max_age": None,
        "max_annual_income": None,
        "income_note": "No income limit applies",
        "requires_no_pension": False,
        "requires_disability": False,
        "benefits": (
            "A state-issued senior citizen identity card that serves as age proof and is used "
            "to access the facilities and concessions Karnataka notifies for senior citizens. "
            "The card itself is issued free of application fee. Ask the issuing centre which "
            "current concessions apply, because they are notified separately by the State."
        ),
        "benefit_amount": "Free application (service charge at assisted centres); state senior citizen identity",
        "required_documents": [
            "Age proof",
            "Address proof",
            "Residence certificate",
            "Passport-size photograph",
            "Blood group report, if available",
        ],
        "application_steps": (
            "1. Apply online on Seva Sindhu (Application for Senior Citizen Card) or at a "
            "Grama One, Bapuji Seva Kendra or Karnataka One centre.\n"
            "2. Upload or submit the documents listed above.\n"
            "3. The department verifies age and residence.\n"
            "4. The card is issued, usually within about 21 days, and can be downloaded from "
            "the portal or collected at the centre."
        ),
        "official_url": "https://sevasindhuservices.karnataka.gov.in/directApply.do?serviceId=92",
        "helpline": "Seva Sindhu helpdesk; Department for the Empowerment of Differently Abled and Senior Citizens",
        "verified_source": "sevasindhu.karnataka.gov.in service page; dwdsc.karnataka.gov.in",
        "last_verified_on": VERIFIED_ON,
        "is_active": True,
    },
]


def sync_government_schemes(commit=True):
    """Insert any catalogue scheme that is not in the database yet.

    Existing rows (including administrator edits and verification dates) are left
    untouched, so this is safe to run at every application start.
    """
    from extensions import db
    from models import GovernmentScheme

    existing = {
        slug for (slug,) in db.session.query(GovernmentScheme.slug).all()
    }
    created = 0
    for payload in SCHEME_SEED:
        if payload["slug"] in existing:
            continue
        data = dict(payload)
        data["required_documents"] = list(data.get("required_documents") or [])
        db.session.add(GovernmentScheme(**data))
        created += 1
    if created and commit:
        db.session.commit()
    return created
