import type { StaffType, UserRole } from '../../types';

/** Plain-language help for one page, written for someone who has never used a HIS. */
export interface Guide {
  /** One sentence: what this page is for. */
  purpose: string;
  /** What to do, in order, using the exact button names on the screen. */
  steps: string[];
  /** Something to try with the demo data, and where the result shows up elsewhere. */
  tryIt?: string;
}

type Audience = UserRole | StaffType;
type GuideSet = Partial<Record<Audience | 'all', Guide>>;

const GUIDES: Record<string, GuideSet> = {
  '/dashboard': {
    admin: {
      purpose: 'A live summary of the whole clinic: patients, appointments and money.',
      steps: [
        'Choose a period with the From and To dates. Every number and chart below follows it.',
        'The four boxes show patients seen, appointments, money collected and money still owed.',
        'The bar chart shows how many appointments happened on each day of the period.',
        'Top ICD-10 diagnoses lists the most common diagnosis codes on visits and invoices.',
      ],
      tryIt:
        'Pay an invoice on the Billing page, then come back: Collected revenue goes up and Outstanding balance goes down.',
    },
    staff: {
      purpose: 'A summary of the clinical work: patients seen, booked visits and rehab plans.',
      steps: [
        'Choose a period with the From and To dates.',
        'The boxes count patients seen, booked appointments and active rehabilitation plans.',
        'The chart shows visits per day; Top ICD-10 diagnoses shows the most common codes.',
      ],
    },
    patient: {
      purpose: 'Your own summary: upcoming visits, your rehab plan and what you owe.',
      steps: [
        'Upcoming appointments: visits you have booked. Book or cancel them in Appointments.',
        'Active rehab plans: exercise plans from your physiotherapist (see Rehab & Physio Plans).',
        'Balance due: what you still have to pay. Pay it from the Billing page.',
      ],
    },
  },
  '/users': {
    admin: {
      purpose: 'Create and manage the accounts of staff (doctors, physiotherapists, ...).',
      steps: [
        'Click Add Account and fill Full Name, Email and an Initial Password.',
        'Choose System Role = Staff, then the Staff Type (doctor, physiotherapist, radiologist or nurse).',
        'Use the role filter to find people quickly.',
        'Deactivate an account to stop that person signing in. Their history is kept.',
        'Patients do not need to be created here: they register themselves from the sign-in page.',
      ],
      tryIt:
        'Find dr.hassan@hcis.test: he is the doctor of several demo patients, and his actions appear in the Access Log.',
    },
  },
  '/operations': {
    all: {
      purpose: 'Day-to-day running of the clinic: supplies, the waiting list and planning.',
      steps: [
        'Clinic inventory: add an item with its SKU (short code), name and reorder level.',
        'An item shows "Low stock" when its quantity is at or below its reorder level. Click View to see every stock movement.',
        'Smart waiting list: tests that were ordered but have no date yet, most urgent first. Book them from the RIS Worklist page.',
        'What-if simulator: change rooms, slot length or no-show rate and click Run scenario to see how long patients would wait.',
        'Storage consistency: click Run check to make sure every image in the database is really stored in PACS.',
      ],
      tryIt:
        'Aya Magdy and Sherif Mostafa are on the waiting list. Schedule Aya’s MRI in RIS Worklist and she leaves this list.',
    },
  },
  '/access-log': {
    admin: {
      purpose:
        'A record of who looked at or changed patient data, and when. Nobody can edit or delete it.',
      steps: [
        'Each row is one action: the time, the user, what they did and on which record.',
        'Use it to answer “who opened this patient’s file?” or “who changed this invoice?”.',
        'Opening this page is itself written to the log.',
      ],
    },
  },
  '/appointments': {
    patient: {
      purpose: 'Book, see and cancel your visits.',
      steps: [
        'Click New Appointment.',
        'Choose the type of visit (consultation, physiotherapy or imaging) and the clinician.',
        'Pick a day, then one of the free times shown. Past days cannot be booked.',
        'Click Confirm Booking. The visit appears in the list as BOOKED.',
        'To cancel, use the cancel (X) button in the Actions column.',
      ],
    },
    all: {
      purpose: 'The clinic schedule: book visits for patients and record what happened.',
      steps: [
        'Click New Appointment, choose the patient, type, clinician, day and a free time, then Confirm Booking.',
        'After the visit, click the tick (Mark Completed) in Actions. Use the X to cancel.',
        'Status shows BOOKED, COMPLETED, CANCELLED or NO_SHOW (the patient did not come).',
        'Every booking is also sent to the other hospital systems as an HL7 message (see HL7 Interface).',
      ],
    },
  },
  '/patients': {
    staff: {
      purpose: 'All patients of the clinic. Open one to see the full chart.',
      steps: [
        'Find the patient in the list.',
        'Click the patient to open the chart: summary, notes, orders, diagnoses and images.',
      ],
      tryIt:
        'Open Yasmin Hamdy: she has a wrist fracture with an X-ray, a report, a lab result and a rehab plan.',
    },
  },
  '/patients/': {
    staff: {
      purpose: 'Everything about one patient in one place.',
      steps: [
        'Summary: allergies, problems, consents, pain and movement charts.',
        'Progress notes and Encounters: what happened at each visit. Write a note, then Sign note.',
        'Results & reports: lab results and imaging reports.',
        'Diagnoses: the diagnoses and their ICD-10 codes. Unconfirmed ones wait on the Coding page.',
      ],
    },
  },
  '/my-record': {
    patient: {
      purpose:
        'Your medical record: allergies, problems, results, prescriptions and home exercises.',
      steps: [
        'Home exercise coach: do the exercise your physiotherapist set. Use Start camera coach, Play star game, or type the reps and your pain and click Save set.',
        'My prescriptions: Download PDF to print a prescription.',
        'Summary: your allergies and problems. Add an allergy with Add allergy.',
        'Rehabilitation progress: record your pain (0–10) to help your therapist follow you.',
        'Results & reports shows reports only after the doctor has signed them.',
        'Consent: switch on or off how your data may be shared.',
      ],
    },
  },
  '/clinical-emr': {
    patient: {
      purpose: 'Your past visits with the doctor and your prescriptions.',
      steps: [
        'Clinical Encounter History lists each visit, newest first, with its diagnosis code.',
        'Prescriptions shows medicines prescribed to you.',
      ],
    },
    all: {
      purpose: 'Write and review orthopedic visits for a patient.',
      steps: [
        'Choose the patient in the list at the top.',
        'Under Record New Orthopedic Visit, write the complaint and findings, choose an ICD-10 code and click Save Visit.',
        'To correct a visit, click Edit. The old text is kept: click History to see every version.',
        'Prescriptions: add medicines. HL7 FHIR R4 Payload: the same record in the standard exchange format.',
      ],
      tryIt: 'The ICD-10 code you pick here is the one used on the patient’s invoice in Billing.',
    },
  },
  '/rehab-plans': {
    patient: {
      purpose: 'Your physiotherapy plan, your sessions and your home exercises.',
      steps: [
        'Click your plan to see its goal and dates.',
        'The chart shows your pain going down and your movement (range of motion) going up.',
        'Home exercise coach: do your exercise with the camera or the star game, or type the reps and click Save set.',
      ],
    },
    all: {
      purpose: 'Physiotherapy plans: goals, sessions and home exercises.',
      steps: [
        'Click New Treatment Plan, choose the patient, write the goal and the dates.',
        'Click a plan, then fill Exercises Performed, Pain Score (0–10) and Range of Motion (°) and click Log Session.',
        'The chart shows progress across sessions.',
        'Home exercise coach: set the exercise, levels, maximum pain and days per week, then Save limits. The patient’s app follows these limits.',
      ],
      tryIt:
        'Sets saved by the patient at home appear here under the coach, with their pain after each set.',
    },
  },
  '/dicom-viewer': {
    patient: {
      purpose: 'Your X-ray, CT and MRI images, and the reviewed results.',
      steps: [
        'Click an image study to open it in the viewer.',
        'A result appears only after the doctor has reviewed it.',
      ],
    },
    all: {
      purpose:
        'Upload medical images, view them, and get a fracture estimate from the decision support (CDSS).',
      steps: [
        'Choose the patient, then Upload DICOM Study with a .dcm file. You can link it to a visit.',
        'Click the study to open it in the viewer (Full screen for a bigger view).',
        'Click Run Analysis: the CDSS shows the chance of a fracture in % and marks the area on the image.',
        'Accept or Reject the result. It is support only: the doctor decides.',
        'Add notes and measurements; annotated images are saved in the patient record.',
        'Compare Studies opens two studies side by side, for example CT and MRI.',
      ],
    },
  },
  '/ris': {
    staff: {
      purpose: 'All ordered tests (imaging, lab, rehab) and where each one is in its journey.',
      steps: [
        'Click an order in the Worklist. Its next step appears on the right.',
        'Imaging follows: Requested → Scheduled (pick date, room and radiologist) → Arrived → In progress → Completed → Reported.',
        'For a completed study, write the report: Save draft or Save preliminary, then sign it to make it Final.',
        'Lab orders: Start, then Record result.',
        'A signed report or a lab result appears in the patient’s record and portal.',
      ],
      tryIt:
        'Dina Samy’s MRI report is still a draft: open it, finish the report and sign it, then sign in as dina.samy@hcis.test to see it.',
    },
  },
  '/coding': {
    admin: {
      purpose:
        'Check that diagnoses have the right ICD-10 code, manage code lists and find duplicate patients.',
      steps: [
        'Pending coding review: diagnoses whose ICD-10 code is only suggested. Only a doctor or radiologist can confirm it, so as admin you follow the list.',
        'An invoice linked to an unconfirmed diagnosis is "On hold" in Billing and cannot be paid until the doctor confirms.',
        'Terminology releases: click Load example (or paste a release file), click Validate & import as draft, then Activate.',
        'Possible duplicate patients: two records that may be the same person (similar name, same birth date or phone). Check them before merging.',
        'Download de-identified research export: a file without names, for patients who agreed to research.',
      ],
      tryIt:
        'Mahmoud Fawzy and Mahmoud Fawzi are flagged as possible duplicates. Sign in as a doctor to confirm a pending code.',
    },
    all: {
      purpose: 'Confirm the ICD-10 code of each diagnosis so it can be billed.',
      steps: [
        'Pending coding review: each card is a diagnosis with a suggested ICD-10 code.',
        'Check the suggestion, change it if needed, and click Confirm coding (doctors and radiologists only).',
        'Confirming releases the hold on the patient’s invoice, so it can be paid in Billing.',
        'Possible duplicate patients: records that may be the same person.',
      ],
      tryIt:
        'Confirm S52.5 for Yasmin Hamdy, then open Billing: invoice INV-7 is no longer on hold and shows Pay Now.',
    },
  },
  '/billing': {
    patient: {
      purpose: 'Your invoices and payments.',
      steps: [
        'Each card is one invoice: status (UNPAID, PARTIAL, PAID), date and what you still owe.',
        'If you are insured, the blue label shows what the insurer pays and what you pay.',
        'Click Pay Now to pay (a simulated payment, no real money).',
        '"On hold" means the doctor has not confirmed the diagnosis yet; you can pay after that.',
      ],
    },
    all: {
      purpose: 'Prices of services, invoices and payments.',
      steps: [
        'Services: add a service with its name and price (for example MRI scan, 2500).',
        'Generate Invoice: choose the patient, the services, the ICD-10 code and the due date.',
        'Each invoice shows its status, the insurance split, and "On hold" while its diagnosis waits for coding.',
        'Choose a payment method and click Pay Now to record a payment.',
        'ICD-10 search: look up a code by number or name.',
      ],
      tryIt:
        'Pay an invoice here, then open Dashboard & Reports: the collected and outstanding totals change.',
    },
  },
  '/hl7': {
    all: {
      purpose:
        'Messages this system sends to and receives from the lab and radiology systems, automatically.',
      steps: [
        'You do not need to send anything by hand: booking a visit sends SIU, admitting sends ADT, an order sends ORM and a result sends ORU.',
        'The counters show how many messages were sent, are waiting, are being retried or failed.',
        'Filter by direction or status. Click a message to see its content and the reply (ACK) in the Inspector.',
        'Send queued now retries any message that is still waiting.',
      ],
      tryIt: 'Book an appointment, then come back: a new SIU^S12 message is at the top.',
    },
  },
  '/profile': {
    all: {
      purpose: 'Your own account details.',
      steps: [
        'Change your name, phone or address and click Save Changes.',
        'To change your email, also type your current password.',
      ],
    },
  },
};

/** The guide for a path and user, or undefined when the page has none. */
export function guideFor(
  path: string,
  role: UserRole | undefined,
  staffType?: StaffType | null,
): Guide | undefined {
  const set = GUIDES[path] ?? (path.startsWith('/patients/') ? GUIDES['/patients/'] : undefined);
  if (!set || !role) return undefined;
  return (staffType ? set[staffType] : undefined) ?? set[role] ?? set.all;
}
