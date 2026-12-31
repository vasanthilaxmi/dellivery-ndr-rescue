import { createApp, h } from "vue/dist/vue.esm-browser.prod.js";

const paths = {
  box: "M3 7 12 2 21 7v10l-9 5-9-5z M3 7l9 5 9-5M12 12v10M7.5 4.5l9 5v4",
  send: "M3 3l18 9-18 9 3-9zM6 12h15",
  plus: "M12 5v14 M5 12h14",
  tick: "m4 12 5 5L20 6",
  time: "M12 6v6l4 2M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0",
  chat: "M21 12a9 9 0 0 1-13 8l-5 1 1-5a9 9 0 1 1 17-4M8 10h8M8 14h5",
  warn: "M12 8v5M12 16v.1M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0",
  route: "M3 12h13m-4-4 4 4-4 4 M21 5v14",
  calendar: "M3 6a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM16 2v4M8 2v4M3 10h18",
  pin: "M12 21s-6.5-5.6-6.5-11a6.5 6.5 0 0 1 13 0c0 5.4-6.5 11-6.5 11z M12 12.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z",
  card: "M3 7a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM3 10h18M7 15h4",
  returnBox: "M9 14 4 9l5-5 M20 20v-7a4 4 0 0 0-4-4H4",
  user: "M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2 M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8z",
  lock: "M5 11h14v10H5z M8 11V8a4 4 0 0 1 8 0v3",
  checkCircle: "M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0z m-13.5 0 2.5 2.5 5-5",
  x: "M18 6 6 18 M6 6l12 12",
  shield: "M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z M9 12l2 2 4-4",
};

const eventNames = {
  NDR_RECEIVED: ["box", "Failed delivery received"],
  chat_started: ["chat", "Chat started"],
  slot_proposed: ["time", "New slot proposed"],
  address_proposed: ["chat", "Address correction awaiting confirmation"],
  address_verified: ["tick", "Address update verified in TMS"],
  prepaid_proposed: ["chat", "Online payment offered"],
  prepaid_verified: ["tick", "Payment link requested in TMS"],
  rto_proposed: ["chat", "Return awaiting confirmation"],
  rto_verified: ["tick", "Return verified in TMS"],
  address_proposal_withdrawn: ["route", "Address proposal withdrawn"],
  reattempt_proposal_withdrawn: ["route", "Slot proposal withdrawn"],
  prepaid_proposal_withdrawn: ["route", "Payment proposal withdrawn"],
  rto_proposal_withdrawn: ["route", "Return proposal withdrawn"],
  shipment_review: ["warn", "Shipment changed · staff check needed"],
  tms_write_rejected: ["warn", "Update rejected by TMS"],
  pincode_rejected: ["warn", "Pincode check failed"],
  slot_day_requested: ["time", "Time window received · waiting for a date"],
  ai_day_requested: ["time", "Time window received · waiting for a date"],
  slot_window_requested: ["time", "Day received · waiting for a slot"],
  staff_takeover: ["route", "Staff took over the chat"],
  returned_to_bot: ["route", "Returned to bot assistant"],
  reminder_sent: ["chat", "Reminder sent"],
  no_response: ["route", "No reply · sent to staff"],
  delivery_confirmed: ["tick", "Delivered according to TMS"],
  customer_confirmed: ["tick", "Customer confirmed"],
  write_unverified: ["warn", "Write unverified · checking TMS"],
  reattempt_verified: ["tick", "Re-attempt verified in TMS"],
  opt_out_verified: ["tick", "Opt-out verified in TMS"],
  operator_review: ["route", "Sent for human review"],
  retry_escalated: ["warn", "Retries exhausted · sent to staff"],
  complaint: ["warn", "Customer complaint logged"],
  received: ["warn", "Customer says already delivered"],
  shipment_received: ["warn", "Already delivered · staff check needed"],
  shipment_closed: ["warn", "Shipment already closed"],
  redirect: ["chat", "Redirected off-topic message"],
  close_politely: ["route", "Chat closed politely"],
  no_promise: ["warn", "Declined refund or discount request"],
  slot_requested_with_address: ["time", "Slot requested after address update"],
};

const states = {
  open: "Awaiting reply",
  awaiting_confirmation: "Awaiting confirmation",
  processing: "Checking with courier",
  resolved: "Confirmed",
  opted_out: "Opted out",
};

const langNames = {
  en: "English",
  hi: "हिन्दी",
  hinglish: "Hinglish",
  ta: "தமிழ்",
};

const reasonNames = {
  en: {
    CUSTOMER_NOT_REACHABLE: "Customer unreachable",
    ADDRESS_ISSUE: "Address issue",
    FUTURE_DELIVERY_REQUESTED: "Later delivery requested",
    CUSTOMER_REFUSED: "Delivery refused",
    COD_NOT_READY: "Cash unavailable",
  },
  hinglish: {
    CUSTOMER_NOT_REACHABLE: "Sampark nahi ho paaya",
    ADDRESS_ISSUE: "Pata issue",
    FUTURE_DELIVERY_REQUESTED: "Baad mein delivery maangi",
    CUSTOMER_REFUSED: "Delivery mana ki gayi",
    COD_NOT_READY: "Cash tayyar nahi tha",
  },
  hi: {
    CUSTOMER_NOT_REACHABLE: "संपर्क नहीं हो पाया",
    ADDRESS_ISSUE: "पते की समस्या",
    FUTURE_DELIVERY_REQUESTED: "बाद में डिलीवरी का अनुरोध",
    CUSTOMER_REFUSED: "डिलीवरी से मना",
    COD_NOT_READY: "नकद उपलब्ध नहीं",
  },
  ta: {
    CUSTOMER_NOT_REACHABLE: "தொடர்பு கொள்ள முடியவில்லை",
    ADDRESS_ISSUE: "முகவரி சிக்கல்",
    FUTURE_DELIVERY_REQUESTED: "பிறகு டெலிவரி கோரப்பட்டது",
    CUSTOMER_REFUSED: "டெலிவரி மறுக்கப்பட்டது",
    COD_NOT_READY: "பணம் தயாராக இல்லை",
  },
};

const uiText = {
  en: {
    pageTitle: "Your delivery",
    shipment: "SHIPMENT",
    issue: "Issue",
    lastAttempt: "Last attempt",
    reattempt: "Re-attempt",
    addressSaved: "Updated address verified",
    prepaidRequested: "Payment link requested",
    prepaidCaveat: "Complete payment on the courier’s link. No money is collected in this chat.",
    openPayLink: "Open payment link",
    rtoSaved: "Return confirmed",
    rtoNote: "This parcel is marked for return to sender. Contact our team if you need help.",
    noExactTime: "Time windows are approximate in IST. An exact clock time cannot be promised.",
    howToHelp: "How would you like to proceed?",
    confirmFirst: "Nothing changes until you confirm.",
    reschedule: "Reschedule",
    changeSlot: "Change slot",
    rescheduleHint: "Pick a day & window",
    updateAddress: "Update address",
    addressHint: "4 fields · PIN checked",
    payOnline: "Pay online",
    payHint: "Request courier link",
    returnOrder: "Return order",
    returnHint: "Return to sender",
    pickDaySlot: "Choose a date and slot",
    dayRules: "Today or the next 3 days (IST). Sundays are excluded.",
    started: "Started",
    select: "Select",
    addressFormTitle: "Update delivery address",
    addressFormNote: "We’ll check pincode serviceability before asking you to confirm.",
    fieldLine1: "House / Flat No. & Street",
    phLine1: "e.g. Flat 12, Lake Road",
    fieldLandmark: "Landmark",
    phLandmark: "e.g. Near City Park",
    fieldCity: "City",
    phCity: "e.g. Mumbai",
    fieldPin: "6-digit Pincode",
    reviewAddress: "Check address & continue",
    prepaidTitle: "Switch COD to online payment",
    prepaidExplain: "We’ll request a payment link from the courier. Your payment is NOT completed until you pay via that link.",
    requestPrepaid: "Request prepaid link",
    returnTitle: "Return parcel to sender",
    returnExplain: "Please check with someone at home first. We’ll ask you to confirm once before submitting the return.",
    returnAfterBooking: "A re-attempt is already booked. Requesting a return will send this case to our delivery team for review.",
    requestReturn: "Continue with return",
    talkToTeam: "Need help? Talk to our delivery team",
    policyNote: "No refunds, discounts or free delivery can be offered here. All times are in IST.",
    optOut: "Opt out",
    stopPrompt: "Stop all messages & reminders for this contact?",
    confirmStopBtn: "Stop messages",
    cancel: "Cancel",
    assistant: "Delivery assistant",
    deliveryTeam: "Delivery team",
    privateChat: "Private shipment chat",
    staffAssist: "Staff assistance",
    verifyingMsg: "Checking with the courier… Your request is not confirmed yet.",
    teamBanner: "A team member is assisting you here. Automated replies are paused.",
    stoppedBanner: "Messaging stopped. You will not receive further messages or reminders.",
    shipmentChat: "Shipment chat",
    messagingStopped: "Messaging stopped",
    transferred: "Transferred to the operations team",
    confirmBeforeSave: "Review carefully — nothing is saved until you confirm.",
    editDetails: "Edit details",
    rtoConfirmHint: "Did someone at home order this? Confirm only if you want it returned.",
    typePlaceholder: "Type a message (e.g. tomorrow evening)…",
    chatClosed: "This chat is closed",
    footerNote: "All times in IST · Scheduling a re-attempt does not confirm delivery.",
    propReattempt: "Confirm new delivery slot",
    propAddress: "Confirm updated address",
    propPrepaid: "Confirm switch to prepaid",
    propRto: "Confirm return to sender",
    lblDate: "Date",
    lblWindow: "Time window",
    lblLine1: "Address",
    lblLandmark: "Landmark",
    lblCity: "City",
    lblPin: "Pincode",
    lblMode: "Payment",
    lblReason: "Action",
    valPrepaid: "COD → Prepaid (courier link)",
    valRto: "Return to sender (RTO)",
    errLine1: "Enter house/flat number and street name (e.g. Flat 12, Lake Road).",
    errLandmark: "Enter a nearby landmark (e.g. Near City Park).",
    errCity: "Enter the city or town name.",
    errPin: "Enter a valid 6-digit pincode.",
    errChars: "Avoid ?, @ or links in address fields.",
    today: "Today",
    tomorrow: "Tomorrow",
  },
  hinglish: {
    pageTitle: "Aapki delivery",
    shipment: "SHIPMENT",
    issue: "Samasya",
    lastAttempt: "Pichhli koshish",
    reattempt: "Agla slot",
    addressSaved: "Naya pata verify hua",
    prepaidRequested: "Payment link mangvaya gaya",
    prepaidCaveat: "Courier ke link se pay karein. Is chat mein koi paisa nahi liya jata.",
    openPayLink: "Payment link kholein",
    rtoSaved: "Return confirm hua",
    rtoNote: "Yeh parcel wapas bhejne ke liye mark ho gaya hai. Madad ke liye team se sampark karein.",
    noExactTime: "Time window IST mein lagbhag hota hai. Exact time ka wada nahi kiya jata.",
    howToHelp: "Aap kya karna chahenge?",
    confirmFirst: "Aapke confirm karne se pehle kuch nahi badlega.",
    reschedule: "Naya slot",
    changeSlot: "Slot badlein",
    rescheduleHint: "Din aur time chunein",
    updateAddress: "Pata badlein",
    addressHint: "4 fields · PIN check",
    payOnline: "Online pay",
    payHint: "Courier link mangvayein",
    returnOrder: "Return karein",
    returnHint: "Sender ko wapas",
    pickDaySlot: "Din aur slot chunein",
    dayRules: "Aaj ya agle 3 din (IST). Sunday chhodkar.",
    started: "Shuru hua",
    select: "Chunein",
    addressFormTitle: "Delivery ka pata badlein",
    addressFormNote: "Confirm karne se pehle hum pincode serviceability check karenge.",
    fieldLine1: "Ghar / Flat No. aur Gali",
    phLine1: "jaise Flat 12, Lake Road",
    fieldLandmark: "Landmark",
    phLandmark: "jaise Near City Park",
    fieldCity: "Shehar (City)",
    phCity: "jaise Mumbai",
    fieldPin: "6 digit Pincode",
    reviewAddress: "Pata check karein",
    prepaidTitle: "COD se online payment badlein",
    prepaidExplain: "Hum courier se payment link mangvayenge. Jab tak aap us link par pay nahi karte, payment poora nahi hota.",
    requestPrepaid: "Prepaid link mangvayein",
    returnTitle: "Parcel wapas bhejein",
    returnExplain: "Pehle ghar par check kar lein. Return se pehle hum ek baar confirm karvayenge.",
    returnAfterBooking: "Re-attempt pehle se book hai. Return request humari team review karegi.",
    requestReturn: "Return ke liye aage badhein",
    talkToTeam: "Madad chahiye? Delivery team se baat karein",
    policyNote: "Refund, discount ya free delivery yahan nahi mil sakte. Sabhi samay IST mein hain.",
    optOut: "Opt out",
    stopPrompt: "Is number par sabhi messages aur reminders band karein?",
    confirmStopBtn: "Messages band karein",
    cancel: "Radd",
    assistant: "Delivery assistant",
    deliveryTeam: "Delivery team",
    privateChat: "Private shipment chat",
    staffAssist: "Staff madad",
    verifyingMsg: "Courier se check ho raha hai… Abhi booking confirm nahi hui hai.",
    teamBanner: "Ab humari team aapki madad karegi. Bot replies pause hain.",
    stoppedBanner: "Messages band ho gaye hain. Ab koi reminder nahi aayega.",
    shipmentChat: "Shipment chat",
    messagingStopped: "Messages band",
    transferred: "Operations team ko transfer kiya gaya",
    confirmBeforeSave: "Dhyan se dekhein — confirm karne se pehle save nahi hoga.",
    editDetails: "Badlein",
    rtoConfirmHint: "Kya ghar mein kisi ne order kiya tha? Tabhi return confirm karein.",
    typePlaceholder: "Message likhein (jaise kal shaam)…",
    chatClosed: "Yeh chat band hai",
    footerNote: "Sabhi samay IST mein · Slot book hone ka matlab delivery confirm nahi hai.",
    propReattempt: "Naya delivery slot confirm karein",
    propAddress: "Naya pata confirm karein",
    propPrepaid: "Prepaid switch confirm karein",
    propRto: "Return confirm karein",
    lblDate: "Tareekh",
    lblWindow: "Slot",
    lblLine1: "Pata",
    lblLandmark: "Landmark",
    lblCity: "Shehar",
    lblPin: "Pincode",
    lblMode: "Payment",
    lblReason: "Action",
    valPrepaid: "COD → Prepaid (courier link)",
    valRto: "Sender ko wapas (RTO)",
    errLine1: "Ghar number aur gali dono likhein (jaise Flat 12, Lake Road).",
    errLandmark: "Paas ka landmark likhein (jaise Near City Park).",
    errCity: "Shehar ka naam likhein.",
    errPin: "Sahi 6 digit pincode likhein.",
    errChars: "?, @ ya links na likhein.",
    today: "Aaj",
    tomorrow: "Kal",
  },
  hi: {
    pageTitle: "आपकी डिलीवरी",
    shipment: "शिपमेंट",
    issue: "कारण",
    lastAttempt: "पिछली कोशिश",
    reattempt: "अगला स्लॉट",
    addressSaved: "नया पता सत्यापित",
    prepaidRequested: "भुगतान लिंक माँगा गया",
    prepaidCaveat: "कूरियर के लिंक पर भुगतान करें। इस चैट में पैसे नहीं लिए जाते।",
    openPayLink: "भुगतान लिंक खोलें",
    rtoSaved: "वापसी की पुष्टि हुई",
    rtoNote: "यह पार्सल वापस भेजने के लिए चिह्नित है। सहायता के लिए टीम से संपर्क करें।",
    noExactTime: "समय विंडो IST में अनुमानित हैं। सटीक समय का वादा नहीं किया जाता।",
    howToHelp: "आप क्या करना चाहेंगे?",
    confirmFirst: "आपकी पुष्टि के बिना कोई बदलाव नहीं होगा।",
    reschedule: "समय चुनें",
    changeSlot: "समय बदलें",
    rescheduleHint: "दिन और स्लॉट",
    updateAddress: "पता बदलें",
    addressHint: "4 जानकारी · पिनकोड जाँच",
    payOnline: "ऑनलाइन भुगतान",
    payHint: "लिंक मँगवाएँ",
    returnOrder: "वापस भेजें",
    returnHint: "प्रेषक को वापसी",
    pickDaySlot: "तारीख और स्लॉट चुनें",
    dayRules: "आज या अगले 3 दिन (IST)। रविवार छोड़कर।",
    started: "शुरू",
    select: "चुनें",
    addressFormTitle: "डिलीवरी का पता बदलें",
    addressFormNote: "पुष्टि से पहले हम पिनकोड की उपलब्धता जाँचेंगे।",
    fieldLine1: "घर / फ्लैट नंबर और गली",
    phLine1: "जैसे Flat 12, Lake Road",
    fieldLandmark: "पहचान (Landmark)",
    phLandmark: "जैसे Near City Park",
    fieldCity: "शहर",
    phCity: "जैसे Mumbai",
    fieldPin: "6 अंकों का पिनकोड",
    reviewAddress: "पता जाँचें और आगे बढ़ें",
    prepaidTitle: "COD से ऑनलाइन भुगतान में बदलें",
    prepaidExplain: "हम कूरियर से भुगतान लिंक मँगवाएँगे। लिंक पर भुगतान करने तक भुगतान पूरा नहीं माना जाएगा।",
    requestPrepaid: "प्रीपेड लिंक मँगवाएँ",
    returnTitle: "पार्सल वापस भेजें",
    returnExplain: "कृपया पहले घर में पूछ लें। वापसी दर्ज करने से पहले हम पुष्टि माँगेंगे।",
    returnAfterBooking: "दोबारा प्रयास पहले से बुक है। वापसी के अनुरोध की समीक्षा हमारी टीम करेगी।",
    requestReturn: "वापसी के लिए आगे बढ़ें",
    talkToTeam: "मदद चाहिए? डिलीवरी टीम से बात करें",
    policyNote: "यहाँ रिफंड, छूट या मुफ़्त डिलीवरी नहीं दी जा सकती। सभी समय IST में हैं।",
    optOut: "संदेश बंद करें",
    stopPrompt: "इस नंबर पर सभी संदेश और रिमाइंडर बंद करें?",
    confirmStopBtn: "संदेश बंद करें",
    cancel: "रद्द",
    assistant: "डिलीवरी सहायक",
    deliveryTeam: "डिलीवरी टीम",
    privateChat: "निजी शिपमेंट चैट",
    staffAssist: "टीम सहायता",
    verifyingMsg: "कूरियर से जाँच हो रही है… अभी बुकिंग पक्की नहीं हुई है।",
    teamBanner: "हमारी टीम यहाँ मदद कर रही है। ऑटोमेटेड जवाब रुके हुए हैं।",
    stoppedBanner: "संदेश बंद कर दिए गए हैं। अब कोई रिमाइंडर नहीं आएगा।",
    shipmentChat: "शिपमेंट चैट",
    messagingStopped: "संदेश बंद",
    transferred: "ऑपरेशंस टीम को सौंपा गया",
    confirmBeforeSave: "कृपया जाँचें — आपकी पुष्टि के बाद ही बदलाव होगा।",
    editDetails: "बदलें",
    rtoConfirmHint: "क्या घर में किसी ने ऑर्डर किया था? तभी वापसी की पुष्टि करें।",
    typePlaceholder: "संदेश लिखें (जैसे कल शाम)…",
    chatClosed: "यह चैट बंद है",
    footerNote: "सभी समय IST में · पुनः प्रयास बुक होने से डिलीवरी की पुष्टि नहीं होती।",
    propReattempt: "नया डिलीवरी स्लॉट पक्का करें",
    propAddress: "नया पता पक्का करें",
    propPrepaid: "ऑनलाइन भुगतान की पुष्टि",
    propRto: "वापसी की पुष्टि",
    lblDate: "तारीख",
    lblWindow: "समय",
    lblLine1: "पता",
    lblLandmark: "पहचान",
    lblCity: "शहर",
    lblPin: "पिनकोड",
    lblMode: "भुगतान",
    lblReason: "अनुरोध",
    valPrepaid: "COD → प्रीपेड (कूरियर लिंक)",
    valRto: "प्रेषक को वापसी (RTO)",
    errLine1: "घर नंबर और गली का नाम दोनों लिखें।",
    errLandmark: "पास की पहचान (landmark) लिखें।",
    errCity: "शहर का नाम लिखें।",
    errPin: "सही 6 अंकों का पिनकोड लिखें।",
    errChars: "?, @ या लिंक का उपयोग न करें।",
    today: "आज",
    tomorrow: "कल",
  },
  ta: {
    pageTitle: "உங்கள் டெலிவரி",
    shipment: "ஷிப்மெண்ட்",
    issue: "காரணம்",
    lastAttempt: "கடைசி முயற்சி",
    reattempt: "அடுத்த நேரம்",
    addressSaved: "புதிய முகவரி உறுதிப்படுத்தப்பட்டது",
    prepaidRequested: "கட்டண இணைப்பு கோரப்பட்டது",
    prepaidCaveat: "கூரியர் இணைப்பில் பணம் செலுத்தவும். இந்த அரட்டையில் பணம் வசூலிக்கப்படுவதில்லை.",
    openPayLink: "கட்டண இணைப்பைத் திற",
    rtoSaved: "திரும்ப அனுப்புதல் உறுதி",
    rtoNote: "இந்த பார்சல் அனுப்பியவருக்குத் திருப்பி அனுப்ப குறிக்கப்பட்டுள்ளது.",
    noExactTime: "நேர வரம்புகள் IST-இல் தோராயமானவை. துல்லியமான நேரத்தை உறுதியளிக்க முடியாது.",
    howToHelp: "எப்படி உதவலாம்?",
    confirmFirst: "நீங்கள் உறுதிப்படுத்தும் வரை மாற்றம் செய்யப்படாது.",
    reschedule: "புதிய நேரம்",
    changeSlot: "நேரம் மாற்று",
    rescheduleHint: "நாள் மற்றும் நேரம்",
    updateAddress: "முகவரி மாற்று",
    addressHint: "4 விவரங்கள் · PIN சரிபார்ப்பு",
    payOnline: "ஆன்லைன் கட்டணம்",
    payHint: "இணைப்பு கோரவும்",
    returnOrder: "திருப்பி அனுப்பு",
    returnHint: "அனுப்பியவருக்கு திரும்ப",
    pickDaySlot: "நாள் மற்றும் நேரத்தைத் தேர்வு செய்",
    dayRules: "இன்று அல்லது அடுத்த 3 நாட்கள் (IST). ஞாயிறு இல்லை.",
    started: "தொடங்கியது",
    select: "தேர்வு",
    addressFormTitle: "டெலிவரி முகவரியை மாற்று",
    addressFormNote: "உறுதிப்படுத்தும் முன் அஞ்சல் குறியீட்டுச் சேவையைச் சரிபார்ப்போம்.",
    fieldLine1: "வீட்டு எண் & தெரு",
    phLine1: "உ.ம். Flat 12, Lake Road",
    fieldLandmark: "அடையாளம்",
    phLandmark: "உ.ம். Near City Park",
    fieldCity: "நகரம்",
    phCity: "உ.ம். Chennai",
    fieldPin: "6 இலக்க அஞ்சல் குறியீடு",
    reviewAddress: "முகவரியைச் சரிபார்க்கவும்",
    prepaidTitle: "ஆன்லைன் கட்டணமாக மாற்று",
    prepaidExplain: "கூரியரிடமிருந்து கட்டண இணைப்பைக் கோருவோம். அந்த இணைப்பில் செலுத்தும் வரை கட்டணம் நிறைவடையாது.",
    requestPrepaid: "இணைப்பைக் கோரவும்",
    returnTitle: "பார்சலைத் திருப்பி அனுப்பு",
    returnExplain: "வீட்டில் கேட்டுக்கொள்ளவும். திருப்பி அனுப்பும் முன் உறுதிப்படுத்தல் கேட்கப்படும்.",
    returnAfterBooking: "மீண்டும் டெலிவரி ஏற்கனவே பதிவு செய்யப்பட்டுள்ளது. குழு சரிபார்க்கும்.",
    requestReturn: "திருப்பி அனுப்புதலைத் தொடரவும்",
    talkToTeam: "உதவி தேவையா? குழுவுடன் பேசுங்கள்",
    policyNote: "பணம் திரும்ப, தள்ளுபடி அல்லது இலவச டெலிவரி வழங்க முடியாது. அனைத்து நேரமும் IST.",
    optOut: "செய்தி நிறுத்து",
    stopPrompt: "இந்த எண்ணிற்கான அனைத்து செய்திகளையும் நிறுத்தவா?",
    confirmStopBtn: "நிறுத்து",
    cancel: "ரத்து",
    assistant: "டெலிவரி உதவியாளர்",
    deliveryTeam: "டெலிவரி குழு",
    privateChat: "தனிப்பட்ட அரட்டை",
    staffAssist: "குழு உதவி",
    verifyingMsg: "கூரியருடன் சரிபார்க்கப்படுகிறது… இன்னும் உறுதிப்படுத்தப்படவில்லை.",
    teamBanner: "எங்கள் குழு இங்கே உதவுகிறது. தானியங்கி பதில்கள் நிறுத்தப்பட்டுள்ளன.",
    stoppedBanner: "செய்திகள் நிறுத்தப்பட்டன. இனி நினைவூட்டல்கள் வராது.",
    shipmentChat: "டெலிவரி அரட்டை",
    messagingStopped: "செய்திகள் நிறுத்தப்பட்டன",
    transferred: "குழுவிற்கு மாற்றப்பட்டது",
    confirmBeforeSave: "சரிபார்க்கவும் — உறுதிப்படுத்திய பிறகே சேமிக்கப்படும்.",
    editDetails: "திருத்து",
    rtoConfirmHint: "வீட்டில் யாரேனும் ஆர்டர் செய்தார்களா? திருப்பி அனுப்ப வேண்டுமானால் உறுதிப்படுத்தவும்.",
    typePlaceholder: "செய்தி எழுதவும் (உ.ம். நாளை மாலை)…",
    chatClosed: "இந்த அரட்டை மூடப்பட்டது",
    footerNote: "அனைத்து நேரமும் IST · மறுமுயற்சி பதிவு செய்வது டெலிவரி உறுதியல்ல.",
    propReattempt: "புதிய டெலிவரி நேரத்தை உறுதி செய்",
    propAddress: "புதிய முகவரியை உறுதி செய்",
    propPrepaid: "ஆன்லைன் கட்டணத்தை உறுதி செய்",
    propRto: "திருப்பி அனுப்புதலை உறுதி செய்",
    lblDate: "தேதி",
    lblWindow: "நேரம்",
    lblLine1: "முகவரி",
    lblLandmark: "அடையாளம்",
    lblCity: "நகரம்",
    lblPin: "அஞ்சல் குறியீடு",
    lblMode: "கட்டணம்",
    lblReason: "செயல்",
    valPrepaid: "COD → முன்பணம் (கூரியர் இணைப்பு)",
    valRto: "திருப்பி அனுப்புதல் (RTO)",
    errLine1: "வீட்டு எண் மற்றும் தெரு பெயரை உள்ளிடவும்.",
    errLandmark: "அருகிலுள்ள அடையாளத்தை உள்ளிடவும்.",
    errCity: "நகரத்தின் பெயரை உள்ளிடவும்.",
    errPin: "சரியான 6 இலக்க அஞ்சல் குறியீட்டை உள்ளிடவும்.",
    errChars: "?, @ அல்லது இணைப்புகளைத் தவிர்க்கவும்.",
    today: "இன்று",
    tomorrow: "நாளை",
  },
  te: {
    pageTitle: "మీ డెలివరీ",
    shipment: "షిప్‌మెంట్",
    issue: "సమస్య",
    lastAttempt: "చివరి ప్రయత్నం",
    reattempt: "తదుపరి స్లాట్",
    addressSaved: "కొత్త చిరునామా నిర్ధారించబడింది",
    prepaidRequested: "చెల్లింపు లింక్ అభ్యర్థించబడింది",
    prepaidCaveat: "కొరియర్ లింక్ ద్వారా చెల్లించండి. ఈ చాట్‌లో డబ్బు వసూలు చేయబడదు.",
    openPayLink: "చెల్లింపు లింక్ తెరవండి",
    rtoSaved: "రిటర్న్ నిర్ధారించబడింది",
    rtoNote: "ఈ పార్శిల్ పంపినవారికి తిరిగి పంపడానికి గుర్తించబడింది.",
    noExactTime: "సమయ విండోలు ISTలో సుమారుగా ఉంటాయి. ఖచ్చితమైన నిమిషం హామీ ఇవ్వలేము.",
    howToHelp: "నేను ఎలా సహాయం చేయగలను?",
    confirmFirst: "మీరు నిర్ధారించే వరకు ఏ మార్పు సేవ్ చేయబడదు.",
    reschedule: "కొత్త సమయం",
    changeSlot: "సమయం మార్చు",
    rescheduleHint: "రోజు మరియు సమయం",
    updateAddress: "చిరునామా మార్చు",
    addressHint: "4 వివరాలు · PIN తనిఖీ",
    payOnline: "ఆన్‌లైన్ చెల్లింపు",
    payHint: "లింక్ అభ్యర్థించండి",
    returnOrder: "ఆర్డర్ రిటర్న్",
    returnHint: "పంపినవారికి తిరిగి",
    pickDaySlot: "తేదీ మరియు సమయాన్ని ఎంచుకోండి",
    dayRules: "ఈరోజు లేదా తర్వాతి 3 రోజులు (IST). ఆదివారం లేదు.",
    started: "ప్రారంభమైంది",
    select: "ఎంచుకోండి",
    addressFormTitle: "డెలివరీ చిరునామాను అప్‌డేట్ చేయండి",
    addressFormNote: "నిర్ధారించమని అడిగే ముందు మేము పిన్‌కోడ్ సేవను తనిఖీ చేస్తాము.",
    fieldLine1: "ఇంటి నంబర్ & వీధి",
    phLine1: "ఉదా. Flat 12, Lake Road",
    fieldLandmark: "ల్యాండ్‌మార్క్",
    phLandmark: "ఉదా. Near City Park",
    fieldCity: "నగరం",
    phCity: "ఉదా. Hyderabad",
    fieldPin: "6-అంకెల పిన్‌కోడ్",
    reviewAddress: "చిరునామాను తనిఖీ చేయండి",
    prepaidTitle: "ఆన్‌లైన్ చెల్లింపుకు మారండి",
    prepaidExplain: "మేము కొరియర్ నుండి చెల్లింపు లింక్ అభ్యర్థిస్తాము. మీరు ఆ లింక్‌లో చెల్లించే వరకు చెల్లింపు పూర్తి కాదు.",
    requestPrepaid: "చెల్లింపు లింక్ అభ్యర్థించండి",
    returnTitle: "పార్శిల్ తిరిగి పంపండి",
    returnExplain: "ఇంట్లో ఎవరైనా ఆర్డర్ చేశారో లేదో అడగండి. రిటర్న్ సేవ్ చేసే ముందు మేము నిర్ధారణ అడుగుతాము.",
    returnAfterBooking: "రీ-అటెంప్ట్ ఇప్పటికే బుక్ అయింది. మా బృందం పరిశీలిస్తుంది.",
    requestReturn: "రిటర్న్‌తో కొనసాగండి",
    talkToTeam: "సహాయం కావాలా? మా బృందంతో మాట్లాడండి",
    policyNote: "రిఫండ్‌లు, డిస్కౌంట్లు లేదా ఉచిత డెలివరీ ఇవ్వలేము. సమయాలు ISTలో ఉంటాయి.",
    optOut: "సందేశాలు ఆపు",
    stopPrompt: "ఈ నంబర్‌కు వచ్చే అన్ని సందేశాలను ఆపమంటారా?",
    confirmStopBtn: "సందేశాలు ఆపు",
    cancel: "రద్దు",
    assistant: "డెలివరీ సహాయకుడు",
    deliveryTeam: "డెలివరీ బృందం",
    privateChat: "ప్రైవేట్ చాట్",
    staffAssist: "సిబ్బంది సహాయం",
    verifyingMsg: "కొరియర్‌తో తనిఖీ చేయబడుతోంది… ఇంకా నిర్ధారించబడలేదు.",
    teamBanner: "మా బృందం ఇక్కడ సహాయం చేస్తోంది. ఆటోమేటెడ్ రిప్లైలు ఆపబడ్డాయి.",
    stoppedBanner: "సందేశాలు ఆపబడ్డాయి. ఇకపై రిమైండర్‌లు పంపబడవు.",
    shipmentChat: "షిప్‌మెంట్ చాట్",
    messagingStopped: "సందేశాలు ఆపబడ్డాయి",
    transferred: "బృందానికి బదిలీ చేయబడింది",
    confirmBeforeSave: "వివరాలను తనిఖీ చేయండి — మీరు నిర్ధారించిన తర్వాతే సేవ్ చేయబడుతుంది.",
    editDetails: "మార్చు",
    rtoConfirmHint: "ఇంట్లో ఎవరైనా ఆర్డర్ చేశారా? తిరిగి పంపాలంటే మాత్రమే నిర్ధారించండి.",
    typePlaceholder: "సందేశం రాయండి (ఉదా. రేపు సాయంత్రం)…",
    chatClosed: "ఈ చాట్ మూసివేయబడింది",
    footerNote: "అన్ని సమయాలు IST · రీ-అటెంప్ట్ బుక్ చేయడం డెలివరీ గ్యారెంటీ కాదు.",
    propReattempt: "కొత్త డెలివరీ స్లాట్ నిర్ధారించండి",
    propAddress: "కొత్త చిరునామాను నిర్ధారించండి",
    propPrepaid: "ప్రీపెయిడ్‌కు మారడాన్ని నిర్ధారించండి",
    propRto: "రిటర్న్‌ను నిర్ధారించండి",
    lblDate: "తేదీ",
    lblWindow: "సమయం",
    lblLine1: "చిరునామా",
    lblLandmark: "ల్యాండ్‌మార్క్",
    lblCity: "నగరం",
    lblPin: "పిన్‌కోడ్",
    lblMode: "చెల్లింపు",
    lblReason: "చర్య",
    valPrepaid: "COD → ప్రీపెయిడ్ (కొరియర్ లింక్)",
    valRto: "పంపినవారికి తిరిగి (RTO)",
    errLine1: "ఇంటి నంబర్ మరియు వీధిని నమోదు చేయండి.",
    errLandmark: "దగ్గరలోని ల్యాండ్‌మార్క్ నమోదు చేయండి.",
    errCity: "నగరం పేరును నమోదు చేయండి.",
    errPin: "సరైన 6-అంకెల పిన్‌కోడ్ నమోదు చేయండి.",
    errChars: "చిరునామాలో ?, @ లేదా లింక్‌లను వాడవద్దు.",
    today: "ఈరోజు",
    tomorrow: "రేపు",
  },
};

const SLOT_META = [
  { key: "morning", range: "06:00–11:59", startHour: 6 },
  { key: "afternoon", range: "12:00–16:59", startHour: 12 },
  { key: "evening", range: "17:00–21:59", startHour: 17 },
];

const time = (iso) =>
  new Date(iso).toLocaleTimeString("en-IN", {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "Asia/Kolkata",
  });

const fullTime = (iso) =>
  new Date(iso).toLocaleString("en-GB", {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    hour12: true,
    timeZone: "Asia/Kolkata",
  }) + " IST";

const dayLabel = (iso) =>
  new Date(iso + "T12:00:00+05:30").toLocaleDateString("en-GB", {
    weekday: "short",
    day: "numeric",
    month: "short",
    timeZone: "Asia/Kolkata",
  });

const todayIstIso = () =>
  new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Kolkata",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());

const currentIstHour = () =>
  Number(
    new Intl.DateTimeFormat("en-GB", {
      timeZone: "Asia/Kolkata",
      hour: "2-digit",
      hour12: false,
    }).format(new Date()),
  );

const readInvitation = () => {
  const params = new URLSearchParams(location.hash.slice(1));
  return { chat: params.get("chat"), ticket: params.get("ticket") };
};
const initialInvitation = readInvitation();
const selected = initialInvitation.chat,
  auth = initialInvitation.ticket;

const labels = {
  en: ["Morning", "Afternoon", "Evening", "Yes, confirm", "Change slot", "Yes"],
  hi: ["सुबह", "दोपहर", "शाम", "हाँ, पुष्टि करें", "समय बदलें", "हाँ"],
  hinglish: [
    "Subah",
    "Dopahar",
    "Shaam",
    "Haan, confirm",
    "Time badlein",
    "Haan",
  ],
  ta: ["காலை", "மதியம்", "மாலை", "ஆம், உறுதி", "நேரம் மாற்று", "ஆம்"],
  te: ["ఉదయం", "మధ్యాహ్నం", "సాయంత్రం", "అవును, నిర్ధారించు", "సమయం మార్చు", "అవును"],
};

async function api(url, data, method) {
  const res = await fetch("/api/" + url, {
    headers: {
      "Content-Type": "application/json",
      ...(auth ? { "X-Chat-Ticket": auth } : {}),
    },
    ...(data
      ? {
          method: method || "POST",
          body: JSON.stringify(data),
        }
      : {}),
  });
  let json = null;
  try {
    json = await res.json();
  } catch {
    json = null;
  }
  if (!res.ok)
    throw Error(json?.detail || "Could not complete request. Please try again.");
  if (json === null)
    throw Error("Received an unexpected response. Please try again.");
  return json;
}

const URL_RE = /(https:\/\/[^\s<>"]+?)(?=[.,;!?)]*(?:\s|$))/;

const app = createApp({
  data() {
    return {
      config: null,
      guest: !!selected,
      password: "",
      staff: false,
      ops: false,
      cases: [],
      metrics: {},
      search: "",
      filter: "",
      reasonFilter: "",
      langFilter: "",
      sortBy: "urgent",
      nowMs: Date.now(),
      showBrands: false,
      brands: [],
      discoveredBrands: [],
      brandForm: {
        brand: "",
        tone: "polite",
        languages: ["en", "hi", "hinglish", "ta"],
        allowed_actions: ["reattempt", "address", "prepaid", "rto"],
      },
      brandSaved: "",
      invite: "",
      copied: false,
      language: "en",
      reason: "CUSTOMER_NOT_REACHABLE",
      syncing: false,
      chat: null,
      busy: false,
      text: "",
      error: "",
      awb: "",
      drop: false,
      day: "",
      choosing: false,
      pending: null,
      activePanel: "",
      addr: { line1: "", landmark: "", city: "", pincode: "" },
      addrError: "",
      confirmStop: false,
      langNames,
      slotOptions: SLOT_META,
    };
  },
  computed: {
    t() {
      return uiText[this.chat?.language] || uiText.en;
    },
    labels() {
      return labels[this.chat?.language] || labels.en;
    },
    supportedLanguages() {
      const list = this.chat?.supported_languages;
      return list?.length ? list : ["en", "hi", "hinglish", "ta"];
    },
    allowedActions() {
      const list = this.chat?.allowed_actions;
      return list?.length ? list : ["reattempt", "address", "prepaid", "rto"];
    },
    reasonLabel() {
      const code = this.chat?.reason_code;
      const map = reasonNames[this.chat?.language] || reasonNames.en;
      return map[code] || code?.toLowerCase().replaceAll("_", " ") || "—";
    },
    opsTabs() {
      const count = (fn) => this.cases.filter(fn).length;
      const isOptedOut = (c) => c.stopped || c.state === "opted_out";
      const isAttention = (c) =>
        !isOptedOut(c) &&
        c.state !== "closed" &&
        (c.handled_by === "human" || c.state === "processing");
      return [
        { key: "", label: "All", count: this.cases.length },
        { key: "attention", label: "Needs attention", count: count(isAttention) },
        {
          key: "human",
          label: "Human review",
          count: count(
            (c) =>
              c.handled_by === "human" && !isOptedOut(c) && c.state !== "closed",
          ),
        },
        {
          key: "processing",
          label: "Checking TMS",
          count: count((c) => c.state === "processing"),
        },
        {
          key: "open",
          label: "Open",
          count: count((c) => c.state === "open" && !isOptedOut(c)),
        },
        {
          key: "awaiting_confirmation",
          label: "Awaiting confirm",
          count: count(
            (c) => c.state === "awaiting_confirmation" && !isOptedOut(c),
          ),
        },
        {
          key: "resolved",
          label: "Resolved",
          count: count((c) => c.state === "resolved" && !isOptedOut(c)),
        },
        {
          key: "opted_out",
          label: "Opted out",
          count: count(isOptedOut),
        },
        {
          key: "closed",
          label: "Closed",
          count: count((c) => c.state === "closed" && !isOptedOut(c)),
        },
      ];
    },
    filtered() {
      const q = this.search.trim().toLowerCase();
      const isOptedOut = (c) => c.stopped || c.state === "opted_out";
      const rows = this.cases.filter((c) => {
        if (this.filter) {
          if (this.filter === "attention") {
            if (
              isOptedOut(c) ||
              c.state === "closed" ||
              (c.handled_by !== "human" && c.state !== "processing")
            )
              return false;
          } else if (this.filter === "human") {
            if (c.handled_by !== "human" || isOptedOut(c) || c.state === "closed")
              return false;
          } else if (this.filter === "opted_out") {
            if (!isOptedOut(c)) return false;
          } else if (c.state !== this.filter || isOptedOut(c)) {
            return false;
          }
        }
        if (this.reasonFilter && c.reason_code !== this.reasonFilter)
          return false;
        if (this.langFilter && c.language !== this.langFilter) return false;
        if (
          q &&
          ![c.awb, c.brand, c.reason_code, c.language, c.outcome, c.state]
            .join(" ")
            .toLowerCase()
            .includes(q)
        )
          return false;
        return true;
      });
      const copy = [...rows];
      const rank = (c) => {
        if (isOptedOut(c) || c.state === "closed") return 5;
        if (c.state === "processing") return 0;
        if (c.handled_by === "human") return 1;
        if (c.state === "awaiting_confirmation") return 2;
        if (c.state === "open") return 3;
        return 4;
      };
      if (this.sortBy === "urgent") {
        copy.sort((a, b) => {
          const dr = rank(a) - rank(b);
          if (dr !== 0) return dr;
          return (
            new Date(a.attempted_at || a.created_at) -
            new Date(b.attempted_at || b.created_at)
          );
        });
      } else if (this.sortBy === "oldest") {
        copy.sort(
          (a, b) =>
            new Date(a.attempted_at || a.created_at) -
            new Date(b.attempted_at || b.created_at),
        );
      } else {
        copy.sort(
          (a, b) =>
            new Date(b.last_activity || b.created_at) -
            new Date(a.last_activity || a.created_at),
        );
      }
      return copy;
    },
    events() {
      return (this.chat?.timeline || [])
        .filter((e) => e.entry_type !== "message" && e.description !== "llm_usage")
        .map((e) => {
          const [icon, label] = eventNames[e.description] || [
            "route",
            e.description.replaceAll("_", " "),
          ];
          return { ...e, icon, label };
        });
    },
    messages() {
      return (
        this.chat?.timeline.filter((e) => e.entry_type === "message") || []
      );
    },
    stopped() {
      return this.chat?.stopped || this.chat?.state === "opted_out";
    },
    done() {
      return this.chat?.state === "resolved";
    },
    human() {
      return this.chat?.handled_by === "human";
    },
    canAct() {
      return (
        this.guest &&
        this.chat &&
        !this.human &&
        !this.stopped &&
        this.chat.state !== "closed" &&
        this.chat.state !== "processing" &&
        this.chat.outcome !== "rto"
      );
    },
    showProposalCard() {
      return (
        this.canAct &&
        !!this.chat?.proposal_id &&
        !this.choosing
      );
    },
    outcomeLabel() {
      return {
        address: "Address updated",
        prepaid: "Payment link requested",
        rto: "Return confirmed",
        reattempt: "Rescheduled",
      }[this.chat?.outcome];
    },
    status() {
      return this.stopped
        ? "Opted out"
        : this.human
          ? "Human review"
          : this.done
            ? this.outcomeLabel || "Resolved"
            : this.chat?.state === "closed"
              ? "Closed"
              : states[this.chat?.state] || "Ready";
    },
    statusTone() {
      if (this.stopped) return "tone-stop";
      if (this.human || this.chat?.state === "processing") return "tone-warn";
      if (this.done) return "tone-ok";
      if (this.chat?.state === "awaiting_confirmation") return "tone-info";
      if (this.chat?.state === "closed") return "tone-muted";
      return "tone-neutral";
    },
    latestPaymentLink() {
      for (let i = this.messages.length - 1; i >= 0; i--) {
        const m = this.messages[i];
        if (m.actor === "ai") {
          const hit = URL_RE.exec(m.description);
          if (hit) return hit[1];
        }
      }
      return "";
    },
    proposalIcon() {
      return {
        reattempt: "calendar",
        address: "pin",
        prepaid: "card",
        rto: "returnBox",
      }[this.chat?.proposed_action] || "box";
    },
    proposalTitle() {
      return {
        reattempt: this.t.propReattempt,
        address: this.t.propAddress,
        prepaid: this.t.propPrepaid,
        rto: this.t.propRto,
      }[this.chat?.proposed_action] || this.t.confirmBeforeSave;
    },
    proposalFields() {
      const p = this.chat?.pending_outcome;
      const kind = this.chat?.proposed_action;
      if (kind === "reattempt" && p) {
        return [
          { label: this.t.lblDate, value: dayLabel(p.date) },
          {
            label: this.t.lblWindow,
            value: `${this.slotLabel(p.slot)} (${this.slotRange(p.slot)} IST)`,
          },
        ];
      }
      if (kind === "address" && p) {
        return [
          { label: this.t.lblLine1, value: p.line1 },
          { label: this.t.lblLandmark, value: p.landmark },
          { label: this.t.lblCity, value: p.city },
          { label: this.t.lblPin, value: p.pincode },
        ];
      }
      if (kind === "prepaid") {
        return [{ label: this.t.lblMode, value: this.t.valPrepaid }];
      }
      if (kind === "rto") {
        return [{ label: this.t.lblReason, value: this.t.valRto }];
      }
      return [];
    },
  },
  async mounted() {
    this.onHashChange = () => {
      const next = readInvitation();
      if (next.chat !== selected || next.ticket !== auth) location.reload();
    };
    window.addEventListener("hashchange", this.onHashChange);
    try {
      this.config = await api("config");
      this.day = this.config.days[0];
      if (this.guest && this.config.auth_required && this.config.staff) {
        this.error =
          "This browser is signed in as staff. Use a private window for the customer link.";
        return;
      }
      this.staff = this.config.staff;
      if (this.guest) {
        await this.reload(selected);
        if (this.chat && this.canAct && !this.chat.proposal_id) {
          this.autoSelectPanel();
        }
      } else if (this.staff) await this.dashboard();
      this.timer = setInterval(() => {
        this.nowMs = Date.now();
        this.refresh();
      }, 4000);
    } catch (e) {
      this.error = e.message;
    }
  },
  beforeUnmount() {
    clearInterval(this.timer);
    window.removeEventListener("hashchange", this.onHashChange);
  },
  methods: {
    time,
    fullTime,
    dayLabel,
    async toggleBrands() {
      this.showBrands = !this.showBrands;
      this.brandSaved = "";
      if (this.showBrands) await this.run(this.loadBrands);
    },
    async loadBrands() {
      const d = await api("ops/brands");
      this.brands = d.brands || [];
      this.discoveredBrands = d.discovered || [];
    },
    editBrand(b) {
      this.brandSaved = "";
      this.brandForm = {
        brand: b.brand,
        tone: b.tone,
        languages: [...b.languages],
        allowed_actions: [...b.allowed_actions],
      };
    },
    async saveBrand() {
      await this.run(async () => {
        const name = this.brandForm.brand.trim();
        await api(
          "ops/brands/" + encodeURIComponent(name),
          {
            tone: this.brandForm.tone,
            languages: this.brandForm.languages,
            allowed_actions: this.brandForm.allowed_actions,
          },
          "PUT",
        );
        await this.loadBrands();
        this.brandSaved = "Saved " + name;
      });
    },
    opsReasonLabel(code) {
      return (
        reasonNames.en[code] ||
        code?.toLowerCase().replaceAll("_", " ") ||
        "—"
      );
    },
    isUrgentCase(c) {
      if (!c || c.stopped || c.state === "opted_out" || c.state === "closed")
        return false;
      return c.handled_by === "human" || c.state === "processing";
    },
    caseStateLabel(c) {
      if (!c) return "—";
      if (c.stopped || c.state === "opted_out") return "Opted out";
      if (c.state === "processing") return "Checking TMS";
      if (c.handled_by === "human" && c.state !== "closed") return "Human review";
      if (c.state === "resolved") {
        return (
          {
            reattempt: "Rescheduled",
            address: "Address updated",
            prepaid: "Payment link sent",
            rto: "Return confirmed",
          }[c.outcome] || "Resolved"
        );
      }
      if (c.state === "awaiting_confirmation") {
        const k = {
          reattempt: "slot",
          address: "address",
          prepaid: "prepaid",
          rto: "return",
        }[c.proposed_action];
        return k ? `Confirm ${k}` : "Awaiting confirm";
      }
      if (c.state === "closed") return "Closed";
      return "Awaiting reply";
    },
    caseTone(c) {
      if (!c) return "tone-neutral";
      if (c.stopped || c.state === "opted_out") return "tone-stop";
      if (c.state === "processing" || (c.handled_by === "human" && c.state !== "closed"))
        return "tone-warn";
      if (c.state === "resolved") return "tone-ok";
      if (c.state === "awaiting_confirmation") return "tone-info";
      if (c.state === "closed") return "tone-muted";
      return "tone-neutral";
    },
    caseAgeMinutes(c) {
      const start = c?.attempted_at || c?.created_at;
      if (!start) return null;
      const end =
        c.state === "resolved" && c.resolved_at
          ? new Date(c.resolved_at).getTime()
          : this.nowMs;
      return Math.max(0, Math.floor((end - new Date(start).getTime()) / 60000));
    },
    caseAge(c) {
      const mins = this.caseAgeMinutes(c);
      if (mins == null) return "—";
      if (mins < 60) return `${mins}m`;
      const h = Math.floor(mins / 60);
      const m = mins % 60;
      if (h < 24) return m ? `${h}h ${m}m` : `${h}h`;
      return `${Math.floor(h / 24)}d ${h % 24}h`;
    },
    ageTone(c) {
      if (
        !c ||
        c.stopped ||
        c.state === "opted_out" ||
        c.state === "resolved" ||
        c.state === "closed"
      )
        return "age-muted";
      const mins = this.caseAgeMinutes(c);
      if (mins == null) return "age-muted";
      if (mins >= 120) return "age-high";
      if (mins >= 30) return "age-warn";
      return "age-ok";
    },
    canDo(action) {
      return this.allowedActions.includes(action);
    },
    slotLabel(key) {
      const idx = SLOT_META.findIndex((s) => s.key === key);
      return idx >= 0 ? this.labels[idx] : key;
    },
    slotRange(key) {
      return SLOT_META.find((s) => s.key === key)?.range || "";
    },
    relativeDay(iso) {
      const today = todayIstIso();
      if (iso === today) return this.t.today;
      const next = new Date(today + "T12:00:00+05:30");
      next.setDate(next.getDate() + 1);
      const tmr = new Intl.DateTimeFormat("en-CA", {
        timeZone: "Asia/Kolkata",
        year: "numeric",
        month: "2-digit",
        day: "2-digit",
      }).format(next);
      if (iso === tmr) return this.t.tomorrow;
      return "";
    },
    isSlotStarted(iso, slotKey) {
      if (iso !== todayIstIso()) return false;
      const meta = SLOT_META.find((s) => s.key === slotKey);
      return meta ? currentIstHour() >= meta.startHour : false;
    },
    splitPaymentMessage(m) {
      if (m.actor !== "ai" || !m.description?.includes("https://")) return null;
      const hit = URL_RE.exec(m.description);
      if (!hit) return null;
      const start = hit.index;
      return {
        before: m.description.slice(0, start),
        url: hit[1],
        after: m.description.slice(start + hit[1].length),
      };
    },
    autoSelectPanel() {
      const reason = this.chat?.reason_code;
      if (reason === "ADDRESS_ISSUE" && this.canDo("address"))
        this.activePanel = "address";
      else if (reason === "COD_NOT_READY" && this.canDo("prepaid") && this.chat?.outcome !== "prepaid")
        this.activePanel = "prepaid";
      else if (reason === "CUSTOMER_REFUSED" && this.canDo("rto"))
        this.activePanel = "return";
      else if (this.canDo("reattempt"))
        this.activePanel = "reschedule";
    },
    togglePanel(name) {
      this.addrError = "";
      this.activePanel = this.activePanel === name ? "" : name;
    },
    openMobilePanel(name) {
      this.addrError = "";
      this.activePanel = name;
      this.$nextTick(() => {
        const panel = document.querySelector(".actions-card");
        panel?.scrollIntoView({ behavior: "smooth", block: "start" });
      });
    },
    editProposal() {
      this.choosing = true;
      const kind = this.chat?.proposed_action;
      if (kind === "reattempt") {
        const d = this.chat?.pending_outcome?.date;
        if (d && this.config?.days?.includes(d)) this.day = d;
        this.activePanel = "reschedule";
      } else if (kind === "address") {
        const p = this.chat?.pending_outcome || {};
        this.addr = {
          line1: p.line1 || "",
          landmark: p.landmark || "",
          city: p.city || "",
          pincode: p.pincode || "",
        };
        this.addrError = "";
        this.activePanel = "address";
      } else {
        this.$nextTick(() => this.$refs.msgInput?.focus());
      }
      if (window.innerWidth <= 900 && (kind === "reattempt" || kind === "address")) {
        this.$nextTick(() => {
          document.querySelector(".actions-card")?.scrollIntoView({
            behavior: "smooth",
            block: "start",
          });
        });
      }
    },
    async submitSlot(iso, slotKey) {
      if (!iso) return;
      await this.send(`${iso} ${slotKey}`);
    },
    async submitIntent(phrase) {
      await this.send(phrase);
      if (!this.error) this.activePanel = "";
    },
    async submitAddress() {
      this.addrError = "";
      const clean = (s) => s.replace(/[\r\n]+/g, " ").replace(/,/g, " ").trim();
      const line1 = this.addr.line1.replace(/[\r\n]+/g, " ").trim();
      const landmark = clean(this.addr.landmark);
      const city = clean(this.addr.city);
      const pin = this.addr.pincode.replace(/\D/g, "");
      if (/[?@]|https?:\/\//i.test(`${line1} ${landmark} ${city}`)) {
        this.addrError = this.t.errChars;
        return;
      }
      const hasDigit = /\d/.test(line1);
      const onlyHouseNum = /^[\d/ -]+[a-z]?$/i.test(line1);
      if (!line1 || !hasDigit || onlyHouseNum) {
        this.addrError = this.t.errLine1;
        return;
      }
      if (!landmark) {
        this.addrError = this.t.errLandmark;
        return;
      }
      if (!city) {
        this.addrError = this.t.errCity;
        return;
      }
      if (!/^\d{6}$/.test(pin)) {
        this.addrError = this.t.errPin;
        return;
      }
      const msg = `New address: ${line1}, Landmark: ${landmark}, City: ${city}, ${pin}`;
      await this.send(msg);
      if (!this.error && this.chat?.proposal_id) {
        this.activePanel = "";
      }
    },
    async confirmOptOut() {
      this.confirmStop = false;
      await this.send("STOP");
    },
    async run(fn) {
      if (this.busy) return;
      this.error = "";
      this.busy = true;
      try {
        await fn();
      } catch (e) {
        this.error = e.message;
      } finally {
        this.busy = false;
      }
    },
    async login() {
      await this.run(async () => {
        await api("login", { password: this.password });
        this.password = "";
        this.staff = true;
        await this.dashboard();
      });
    },
    async logout() {
      await api("logout", {});
      location.reload();
    },
    async dashboard() {
      this.chat = null;
      this.ops = true;
      this.invite = "";
      this.text = "";
      this.pending = null;
      this.drop = false;
      const d = await api("ops");
      this.cases = d.cases;
      this.metrics = d.metrics;
    },
    async refresh() {
      if (this.syncing || this.busy || (!this.staff && !this.guest)) return;
      this.syncing = true;
      try {
        if (this.ops && !this.chat) {
          const d = await api("ops");
          if (!this.busy && this.ops && !this.chat) {
            this.cases = d.cases;
            this.metrics = d.metrics;
          }
        } else if (this.chat) await this.reload(this.chat.id, true);
        if (this.error === "Could not refresh. Retrying…") this.error = "";
      } catch (e) {
        if (e.message === "Please sign in.") location.reload();
        else this.error = "Could not refresh. Retrying…";
      } finally {
        this.syncing = false;
      }
    },
    async reload(id, background = false) {
      const staffMode = this.ops;
      const next = await api((staffMode ? "ops/" : "chat/") + id);
      if (
        background &&
        (this.busy || this.chat?.id !== id || staffMode !== this.ops)
      )
        return;
      const changed =
        this.chat?.timeline.length !== next.timeline.length ||
        this.chat?.id !== id;
      const log = this.$refs.log;
      const followLog =
        !log || log.scrollHeight - log.scrollTop - log.clientHeight < 48;
      if (
        next.requested_day &&
        this.config.days.includes(next.requested_day) &&
        (this.chat?.id !== id || next.requested_day !== this.chat?.requested_day)
      )
        this.day = next.requested_day;
      else if (this.chat?.id !== id) this.day = this.config.days[0];
      if (next.stopped || next.state === "closed" || this.chat?.id !== id)
        this.invite = "";
      if (next.proposal_id && next.proposal_id !== this.chat?.proposal_id) {
        this.choosing = false;
      }
      this.chat = { ...next, id };
      if (changed)
        this.$nextTick(() => {
          const f = this.$refs.feed;
          if (f) f.scrollTop = f.scrollHeight;
          const timeline = this.$refs.log;
          if (followLog && timeline) timeline.scrollTop = timeline.scrollHeight;
        });
    },
    async view(id) {
      await this.run(async () => {
        this.text = "";
        this.pending = null;
        this.invite = "";
        this.ops = true;
        await this.reload(id);
      });
    },
    async takeover() {
      await this.run(async () => {
        await api("ops/" + this.chat.id + "/takeover", {});
        await this.reload(this.chat.id);
      });
    },
    async resume() {
      await this.run(async () => {
        await api("ops/" + this.chat.id + "/resume", {});
        await this.reload(this.chat.id);
      });
    },
    async createSandboxNdr() {
      await this.run(async () => {
        const d = await api("ops/sandbox-ndr", {
          reason: this.reason,
          language: this.language,
        });
        this.ops = true;
        this.invite = "";
        this.chat = null;
        this.pending = null;
        this.text = "";
        this.choosing = false;
        this.drop = false;
        await this.reload(d.conversation_id);
      });
    },
    async copyInvite() {
      if (!this.invite) return;
      try {
        await navigator.clipboard.writeText(this.invite);
        this.error = "";
        this.copied = true;
        setTimeout(() => {
          this.copied = false;
        }, 1800);
      } catch {
        this.$refs.linkField?.select();
        this.error = "Copy the selected link using Ctrl+C.";
      }
    },
    async makeInvite() {
      if (!this.staff || !this.ops || this.invite || this.busy) return;
      await this.run(async () => {
        this.copied = false;
        const d = await api("ops/" + this.chat.id + "/invite", {});
        this.invite =
          location.origin + "/#chat=" + this.chat.id + "&ticket=" + d.ticket;
      });
    },
    async start(lost = false, id = "") {
      await this.run(async () => {
        const d = await api("chat", {
          awb: id || null,
          lose_reply: lost,
          reason: this.reason,
          language: this.language,
        });
        this.ops = true;
        this.invite = "";
        this.chat = null;
        this.pending = null;
        this.text = "";
        this.choosing = false;
        this.drop = lost;
        await this.reload(d.conversation_id);
      });
    },
    async chooseLanguage(select) {
      const phrases = {
        auto: "Use automatic language detection",
        en: "Please reply in English",
        hi: "हिंदी में जवाब दें",
        ta: "தமிழில் பதில் சொல்லுங்கள்",
        hinglish: "Hinglish mein reply karo",
      };
      const text = phrases[select.value];
      if (
        this.busy ||
        !this.chat ||
        this.ops ||
        this.human ||
        this.stopped ||
        !text
      )
        return;
      const id = this.chat.id;
      await this.run(async () => {
        await api("chat/" + id + "/messages", {
          text,
          external_id: crypto.randomUUID(),
        });
        if (this.chat?.id === id) await this.reload(id);
      });
      select.value = this.chat?.reply_language || "auto";
    },
    async send(value) {
      if (!this.chat || !value.trim() || this.stopped) return;
      if (
        this.staff &&
        (!this.ops || !this.human || this.chat.state === "closed")
      )
        return;
      if (!this.staff && !this.guest) return;
      await this.run(async () => {
        if (this.staff)
          await api("ops/" + this.chat.id + "/reply", { text: value });
        else {
          if (this.pending?.text !== value)
            this.pending = {
              text: value,
              external_id: crypto.randomUUID(),
              proposal_id: this.chat.proposal_id,
            };
          await api("chat/" + this.chat.id + "/messages", this.pending);
        }
        await this.reload(this.chat.id);
        this.pending = null;
        this.text = "";
        this.choosing = false;
      });
    },
  },
});

app.component("icon", {
  props: ["name", "size"],
  render() {
    return h(
      "svg",
      {
        width: this.size || 20,
        height: this.size || 20,
        viewBox: "0 0 24 24",
        fill: "none",
        stroke: "currentColor",
        "stroke-width": 1.8,
        "stroke-linecap": "round",
        "stroke-linejoin": "round",
        "aria-hidden": "true",
      },
      [h("path", { d: paths[this.name] || "" })],
    );
  },
});

app.mount("#root");
