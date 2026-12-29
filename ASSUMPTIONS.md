# Assumptions

**Who it is for.** A general physician in a small Indian clinic who sees many patients a day and still hands over a paper prescription.

1. **The prescription is the document that matters.** It is what the doctor must sign and the patient takes away, so it comes first and the clinical note stays short.
2. **The doctor has seconds to review, not minutes.** So there is one screen, only doubtful items ask for attention, and any line can be traced to the words behind it.
3. **A blank is safer than a guess.** If a dose, timing or allergy was not said, it stays blank and is flagged.
4. **Medicine, dose, allergy, "no" and "stop" must never be wrong silently.** Plain code checks these, a second AI model re-checks them, and the doctor signs.
5. **Doctors do not say every dose aloud to the patient.** So a short spoken correction can fill the gaps.
6. **Visits mix languages.** The safety checks for numbers, timing and negation cover English, Hindi and Telugu. Other languages can be transcribed but get fewer automatic checks.
7. **Doctors repeat themselves.** "My usuals" turns a repeated prescription into one tap and helps the app recognise those medicine names.
8. **The patient may not read English.** The patient's copy uses pictures and fixed Hindi or Telugu phrases, so translation cannot change a dose.
9. **Generic names are printed in capitals with the brand beside them,** following the Indian Medical Council ethics regulations as amended in 2016.
10. **The clinic has internet, and the patient agrees to being recorded.** If the connection drops, the recording stays on the device and can be retried.

**Left out on purpose:** diagnosis or treatment suggestions, appointments, billing, login and ABDM integration. None of them reduces writing during the visit.

**Not claimed:** the medicine list is a small demo list, all data is made up, and this has not been tested in a clinic.
