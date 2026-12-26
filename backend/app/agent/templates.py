"""Everything the agent can say. Customers never receive free AI text.

Hindi and Tamil need a check by native speakers before a real launch.
"""

from datetime import date

LANGUAGES = ("en", "hi", "hinglish", "ta")

TEXT: dict[str, dict[str, str]] = {
    "hello": {
        "en": "Hi {name}",
        "hi": "नमस्ते {name}",
        "hinglish": "Hi {name}",
        "ta": "வணக்கம் {name}",
    },
    # Openings, one per failure reason
    "open_CUSTOMER_NOT_REACHABLE": {
        "en": "{hello}, this is Dellivery about your {brand} order ({item}). We tried to deliver it but could not reach you. Which day and time suits you: morning, afternoon or evening?",
        "hi": "{hello}, मैं Dellivery से आपके {brand} ऑर्डर ({item}) के बारे में लिख रहा हूँ। हम डिलीवरी के लिए आए थे, पर आपसे संपर्क नहीं हो पाया। किस दिन और किस समय आएँ: सुबह, दोपहर या शाम?",
        "hinglish": "{hello}, Dellivery se aapke {brand} order ({item}) ke baare mein. Hum delivery ke liye aaye the, par aapse contact nahi ho paya. Kis din aur kis time aayein: subah, dopahar ya shaam?",
        "ta": "{hello}, உங்கள் {brand} ஆர்டர் ({item}) பற்றி Dellivery-யிலிருந்து எழுதுகிறோம். டெலிவரிக்கு வந்தோம், ஆனால் உங்களைத் தொடர்புகொள்ள முடியவில்லை. எந்த நாள், எந்த நேரம் வரலாம்: காலை, மதியம் அல்லது மாலை?",
    },
    "open_ADDRESS_ISSUE": {
        "en": "{hello}, this is Dellivery about your {brand} order ({item}). Our courier could not find your address. Please send your house number and street, a landmark and the 6-digit pincode.",
        "hi": "{hello}, मैं Dellivery से आपके {brand} ऑर्डर ({item}) के बारे में लिख रहा हूँ। हमारे कूरियर को आपका पता नहीं मिला। कृपया मकान नंबर और गली, एक लैंडमार्क और 6 अंकों का पिनकोड भेजें।",
        "hinglish": "{hello}, Dellivery se aapke {brand} order ({item}) ke baare mein. Hamare courier ko aapka address nahi mila. Please ghar ka number aur street, ek landmark aur 6 digit ka pincode bhejein.",
        "ta": "{hello}, உங்கள் {brand} ஆர்டர் ({item}) பற்றி Dellivery-யிலிருந்து எழுதுகிறோம். எங்கள் கூரியரால் உங்கள் முகவரியைக் கண்டுபிடிக்க முடியவில்லை. வீட்டு எண் மற்றும் தெரு, ஒரு அடையாள இடம், 6 இலக்க பின்கோடு ஆகியவற்றை அனுப்புங்கள்.",
    },
    "open_FUTURE_DELIVERY_REQUESTED": {
        "en": "{hello}, this is Dellivery about your {brand} order ({item}). You asked us to deliver later. Which day and time suits you: morning, afternoon or evening?",
        "hi": "{hello}, मैं Dellivery से आपके {brand} ऑर्डर ({item}) के बारे में लिख रहा हूँ। आपने बाद में डिलीवरी के लिए कहा था। किस दिन और किस समय आएँ: सुबह, दोपहर या शाम?",
        "hinglish": "{hello}, Dellivery se aapke {brand} order ({item}) ke baare mein. Aapne baad mein delivery ke liye kaha tha. Kis din aur kis time aayein: subah, dopahar ya shaam?",
        "ta": "{hello}, உங்கள் {brand} ஆர்டர் ({item}) பற்றி Dellivery-யிலிருந்து எழுதுகிறோம். பிறகு டெலிவரி செய்யச் சொன்னீர்கள். எந்த நாள், எந்த நேரம் வரலாம்: காலை, மதியம் அல்லது மாலை?",
    },
    "open_CUSTOMER_REFUSED": {
        "en": "{hello}, this is Dellivery about your {brand} order ({item}). Our courier noted that the parcel was not accepted. Would you like us to deliver it again, or return it to the seller?",
        "hi": "{hello}, मैं Dellivery से आपके {brand} ऑर्डर ({item}) के बारे में लिख रहा हूँ। कूरियर के अनुसार पार्सल नहीं लिया गया। क्या हम इसे दोबारा लाएँ, या विक्रेता को वापस भेज दें?",
        "hinglish": "{hello}, Dellivery se aapke {brand} order ({item}) ke baare mein. Courier ke hisaab se parcel nahi liya gaya. Kya hum ise dobara layein, ya seller ko wapas bhej dein?",
        "ta": "{hello}, உங்கள் {brand} ஆர்டர் ({item}) பற்றி Dellivery-யிலிருந்து எழுதுகிறோம். பார்சல் ஏற்கப்படவில்லை என்று கூரியர் தெரிவித்தார். மீண்டும் கொண்டு வரலாமா, அல்லது விற்பனையாளருக்குத் திருப்பி அனுப்பலாமா?",
    },
    "open_COD_NOT_READY": {
        "en": "{hello}, this is Dellivery about your {brand} order ({item}). Cash of ₹{amount} was not ready at delivery. Would you like to pay online, or have us come again on another day?",
        "hi": "{hello}, मैं Dellivery से आपके {brand} ऑर्डर ({item}) के बारे में लिख रहा हूँ। डिलीवरी के समय ₹{amount} नकद तैयार नहीं थे। क्या आप ऑनलाइन भुगतान करेंगे, या हम किसी और दिन आएँ?",
        "hinglish": "{hello}, Dellivery se aapke {brand} order ({item}) ke baare mein. Delivery ke time ₹{amount} cash ready nahi tha. Kya aap online pay karenge, ya hum kisi aur din aayein?",
        "ta": "{hello}, உங்கள் {brand} ஆர்டர் ({item}) பற்றி Dellivery-யிலிருந்து எழுதுகிறோம். டெலிவரி நேரத்தில் ₹{amount} பணம் தயாராக இல்லை. ஆன்லைனில் செலுத்துகிறீர்களா, அல்லது வேறொரு நாள் வரலாமா?",
    },
    "open_OTHER": {
        "en": "{hello}, this is Dellivery about your {brand} order ({item}). We could not deliver it. Would you like us to come again? If yes, which day and time suits you: morning, afternoon or evening?",
        "hi": "{hello}, मैं Dellivery से आपके {brand} ऑर्डर ({item}) के बारे में लिख रहा हूँ। हम इसे डिलीवर नहीं कर पाए। क्या हम दोबारा आएँ? अगर हाँ, तो किस दिन और किस समय: सुबह, दोपहर या शाम?",
        "hinglish": "{hello}, Dellivery se aapke {brand} order ({item}) ke baare mein. Hum ise deliver nahi kar paye. Kya hum dobara aayein? Agar haan, to kis din aur kis time: subah, dopahar ya shaam?",
        "ta": "{hello}, உங்கள் {brand} ஆர்டர் ({item}) பற்றி Dellivery-யிலிருந்து எழுதுகிறோம். எங்களால் டெலிவரி செய்ய முடியவில்லை. மீண்டும் வரலாமா? ஆம் என்றால், எந்த நாள், எந்த நேரம்: காலை, மதியம் அல்லது மாலை?",
    },
    "stop_hint": {
        "en": "Reply STOP to get no more messages.",
        "hi": "संदेश बंद करने के लिए STOP लिखें।",
        "hinglish": "Messages band karne ke liye STOP likhein.",
        "ta": "செய்திகளை நிறுத்த STOP என்று அனுப்புங்கள்.",
    },
    # Questions
    "ask_slot": {
        "en": "Which day and time should we deliver: morning, afternoon or evening?",
        "hi": "हम किस दिन और किस समय आएँ: सुबह, दोपहर या शाम?",
        "hinglish": "Hum kis din aur kis time aayein: subah, dopahar ya shaam?",
        "ta": "எந்த நாள், எந்த நேரம் வரலாம்: காலை, மதியம் அல்லது மாலை?",
    },
    "ask_time": {
        "en": "What time on {date}: morning, afternoon or evening?",
        "hi": "{date} को किस समय आएँ: सुबह, दोपहर या शाम?",
        "hinglish": "{date} ko kis time aayein: subah, dopahar ya shaam?",
        "ta": "{date} அன்று எந்த நேரம் வரலாம்: காலை, மதியம் அல்லது மாலை?",
    },
    "ask_day": {
        "en": "Which day should we come in the {slot}? For example, {date}.",
        "hi": "{slot} के समय किस दिन आएँ? जैसे, {date}।",
        "hinglish": "{slot} ko kis din aayein? Jaise, {date}.",
        "ta": "எந்த நாள் {slot} வரலாம்? உதாரணமாக, {date}.",
    },
    "ask_address": {
        "en": "Please send your house number and street, a landmark and the 6-digit pincode.",
        "hi": "कृपया मकान नंबर और गली, एक लैंडमार्क और 6 अंकों का पिनकोड भेजें।",
        "hinglish": "Please ghar ka number aur street, ek landmark aur 6 digit ka pincode bhejein.",
        "ta": "வீட்டு எண் மற்றும் தெரு, ஒரு அடையாள இடம், 6 இலக்க பின்கோடு ஆகியவற்றை அனுப்புங்கள்.",
    },
    "ask_address_first": {
        "en": "Noted. Our courier could not find your address last time. Please send your house number and street, a landmark and the pincode. If the address we have is correct, reply \"address is correct\".",
        "hi": "ठीक है। पिछली बार कूरियर को आपका पता नहीं मिला था। कृपया मकान नंबर और गली, एक लैंडमार्क और पिनकोड भेजें। अगर पहले वाला पता सही है, तो \"पता सही है\" लिखें।",
        "hinglish": "Theek hai. Pichli baar courier ko aapka address nahi mila tha. Please ghar ka number aur street, ek landmark aur pincode bhejein. Agar pehle wala address sahi hai, to \"address sahi hai\" likhein.",
        "ta": "சரி. கடந்த முறை கூரியரால் உங்கள் முகவரியைக் கண்டுபிடிக்க முடியவில்லை. வீட்டு எண் மற்றும் தெரு, ஒரு அடையாள இடம், பின்கோடு ஆகியவற்றை அனுப்புங்கள். பழைய முகவரி சரியாக இருந்தால், \"முகவரி சரி\" என்று அனுப்புங்கள்.",
    },
    "ask_line1": {
        "en": "Please send your house or flat number with the street or area name.",
        "hi": "कृपया मकान या फ्लैट नंबर के साथ गली या इलाके का नाम भेजें।",
        "hinglish": "Please ghar ya flat number ke saath street ya area ka naam bhejein.",
        "ta": "வீட்டு எண்ணையும் தெரு அல்லது பகுதியின் பெயரையும் அனுப்புங்கள்.",
    },
    "ask_landmark": {
        "en": "Please send a landmark near your home, such as a shop, school or temple.",
        "hi": "कृपया घर के पास का कोई लैंडमार्क बताएँ, जैसे दुकान, स्कूल या मंदिर।",
        "hinglish": "Please ghar ke paas ka koi landmark batayein, jaise dukaan, school ya mandir.",
        "ta": "உங்கள் வீட்டுக்கு அருகில் உள்ள ஒரு அடையாள இடத்தைச் சொல்லுங்கள். உதாரணமாக கடை, பள்ளி அல்லது கோயில்.",
    },
    "ask_pincode": {
        "en": "Please send your 6-digit pincode.",
        "hi": "कृपया अपना 6 अंकों का पिनकोड भेजें।",
        "hinglish": "Please apna 6 digit ka pincode bhejein.",
        "ta": "உங்கள் 6 இலக்க பின்கோடை அனுப்புங்கள்.",
    },
    "bad_pincode": {
        "en": "{pincode} is not a valid pincode, because a pincode has 6 digits. Please check it and send it again.",
        "hi": "{pincode} सही पिनकोड नहीं है, क्योंकि पिनकोड में 6 अंक होते हैं। कृपया जाँचकर दोबारा भेजें।",
        "hinglish": "{pincode} sahi pincode nahi hai, kyunki pincode mein 6 digit hote hain. Please check karke dobara bhejein.",
        "ta": "{pincode} சரியான பின்கோடு அல்ல, ஏனெனில் பின்கோடில் 6 இலக்கங்கள் இருக்கும். சரிபார்த்து மீண்டும் அனுப்புங்கள்.",
    },
    "unserviceable": {
        "en": "Sorry, we do not deliver to pincode {pincode}. Please check it, or send another address where we can deliver.",
        "hi": "माफ़ कीजिए, हम पिनकोड {pincode} पर डिलीवरी नहीं करते। कृपया इसे जाँचें, या कोई दूसरा पता भेजें।",
        "hinglish": "Sorry, hum pincode {pincode} par delivery nahi karte. Please ise check karein, ya koi doosra address bhejein.",
        "ta": "மன்னிக்கவும், {pincode} பின்கோடுக்கு நாங்கள் டெலிவரி செய்வதில்லை. சரிபார்க்கவும், அல்லது வேறொரு முகவரியை அனுப்புங்கள்.",
    },
    "ask_refused": {
        "en": "Would you like us to deliver the parcel again, or return it to the seller?",
        "hi": "क्या हम पार्सल दोबारा लाएँ, या विक्रेता को वापस भेज दें?",
        "hinglish": "Kya hum parcel dobara layein, ya seller ko wapas bhej dein?",
        "ta": "பார்சலை மீண்டும் கொண்டு வரலாமா, அல்லது விற்பனையாளருக்குத் திருப்பி அனுப்பலாமா?",
    },
    "ask_payment": {
        "en": "Would you like to pay online, or have us come again on another day?",
        "hi": "क्या आप ऑनलाइन भुगतान करेंगे, या हम किसी और दिन आएँ?",
        "hinglish": "Kya aap online pay karenge, ya hum kisi aur din aayein?",
        "ta": "ஆன்லைனில் செலுத்துகிறீர்களா, அல்லது வேறொரு நாள் வரலாமா?",
    },
    "ask_change": {
        "en": "No problem. What should we change?",
        "hi": "कोई बात नहीं। क्या बदलना है?",
        "hinglish": "Koi baat nahi. Kya change karna hai?",
        "ta": "பரவாயில்லை. எதை மாற்ற வேண்டும்?",
    },
    # Confirmations. Parts are joined, then followed by confirm_question.
    "part_address": {
        "en": "New address: {address}.",
        "hi": "नया पता: {address}।",
        "hinglish": "Naya address: {address}.",
        "ta": "புதிய முகவரி: {address}.",
    },
    "part_payment-mode": {
        "en": "Payment: change ₹{amount} from cash to online. We will send you a payment link.",
        "hi": "भुगतान: ₹{amount} नकद की जगह ऑनलाइन। हम आपको पेमेंट लिंक भेजेंगे।",
        "hinglish": "Payment: ₹{amount} cash ki jagah online. Hum aapko payment link bhejenge.",
        "ta": "கட்டணம்: ₹{amount} ரொக்கத்துக்குப் பதிலாக ஆன்லைனில். கட்டண இணைப்பை அனுப்புவோம்.",
    },
    "part_reattempt": {
        "en": "Delivery: {date}, {slot}.",
        "hi": "डिलीवरी: {date}, {slot}।",
        "hinglish": "Delivery: {date}, {slot}.",
        "ta": "டெலிவரி: {date}, {slot}.",
    },
    "part_rto": {
        "en": "We will cancel the delivery and return the parcel to the seller. Sometimes a family member places the order, so please check once.",
        "hi": "हम डिलीवरी रद्द करके पार्सल विक्रेता को वापस भेज देंगे। कभी-कभी घर का कोई सदस्य ऑर्डर करता है, इसलिए एक बार पूछ लें।",
        "hinglish": "Hum delivery cancel karke parcel seller ko wapas bhej denge. Kabhi kabhi family mein koi order karta hai, to ek baar pooch lein.",
        "ta": "டெலிவரியை ரத்து செய்து பார்சலை விற்பனையாளருக்குத் திருப்பி அனுப்புவோம். சில நேரம் குடும்பத்தில் ஒருவர் ஆர்டர் செய்திருக்கலாம், ஒருமுறை கேட்டுப் பாருங்கள்.",
    },
    "confirm_question": {
        "en": "Is this correct? Reply YES to confirm.",
        "hi": "क्या यह सही है? पुष्टि के लिए हाँ लिखें।",
        "hinglish": "Kya yeh sahi hai? Confirm karne ke liye HAAN likhein.",
        "ta": "இது சரியா? உறுதிசெய்ய ஆம் என்று அனுப்புங்கள்.",
    },
    # Why we offer a different day
    "not_sunday": {
        "en": "We do not deliver on Sundays. The nearest day is {date}.",
        "hi": "हम रविवार को डिलीवरी नहीं करते। सबसे नज़दीकी दिन {date} है।",
        "hinglish": "Hum Sunday ko delivery nahi karte. Sabse nazdeeki din {date} hai.",
        "ta": "ஞாயிற்றுக்கிழமை டெலிவரி இல்லை. அருகிலுள்ள நாள் {date}.",
    },
    "too_far": {
        "en": "We can only book up to 3 days ahead. The latest day is {date}.",
        "hi": "हम केवल 3 दिन आगे तक बुक कर सकते हैं। सबसे बाद का दिन {date} है।",
        "hinglish": "Hum sirf 3 din aage tak book kar sakte hain. Sabse baad ka din {date} hai.",
        "ta": "3 நாட்கள் வரை மட்டுமே பதிவு செய்ய முடியும். கடைசி நாள் {date}.",
    },
    "slot_passed": {
        "en": "That time today has already passed. The nearest day is {date}.",
        "hi": "आज वह समय निकल चुका है। सबसे नज़दीकी दिन {date} है।",
        "hinglish": "Aaj woh time nikal chuka hai. Sabse nazdeeki din {date} hai.",
        "ta": "இன்று அந்த நேரம் கடந்துவிட்டது. அருகிலுள்ள நாள் {date}.",
    },
    # Results
    "done_reattempt": {
        "en": "Done. Your delivery is booked for {date}, {slot}. Please keep your phone reachable.",
        "hi": "हो गया। आपकी डिलीवरी {date}, {slot} के लिए बुक है। कृपया फ़ोन चालू रखें।",
        "hinglish": "Ho gaya. Aapki delivery {date}, {slot} ke liye book hai. Please phone on rakhein.",
        "ta": "முடிந்தது. உங்கள் டெலிவரி {date}, {slot} என பதிவு செய்யப்பட்டது. தொலைபேசியை ஆன் செய்து வைத்திருங்கள்.",
    },
    "done_address": {
        "en": "Your address is updated.",
        "hi": "आपका पता अपडेट हो गया है।",
        "hinglish": "Aapka address update ho gaya hai.",
        "ta": "உங்கள் முகவரி புதுப்பிக்கப்பட்டது.",
    },
    "done_payment-mode": {
        "en": "You can now pay online here: {link}",
        "hi": "अब आप यहाँ ऑनलाइन भुगतान कर सकते हैं: {link}",
        "hinglish": "Ab aap yahan online pay kar sakte hain: {link}",
        "ta": "இப்போது இங்கே ஆன்லைனில் செலுத்தலாம்: {link}",
    },
    "done_rto": {
        "en": "Done. The delivery is cancelled and the parcel will go back to the seller. Thank you for telling us.",
        "hi": "हो गया। डिलीवरी रद्द कर दी गई है और पार्सल विक्रेता के पास वापस जाएगा। बताने के लिए धन्यवाद।",
        "hinglish": "Ho gaya. Delivery cancel ho gayi hai aur parcel seller ke paas wapas jayega. Batane ke liye thank you.",
        "ta": "முடிந்தது. டெலிவரி ரத்து செய்யப்பட்டது, பார்சல் விற்பனையாளருக்குத் திரும்பும். தெரிவித்ததற்கு நன்றி.",
    },
    "in_progress": {
        "en": "Thank you, we have saved your request. Our system is slow right now, so we will message you here once it is confirmed.",
        "hi": "धन्यवाद, आपका अनुरोध सेव हो गया है। हमारा सिस्टम अभी धीमा है। पक्का होते ही हम यहाँ संदेश भेजेंगे।",
        "hinglish": "Thank you, aapki request save ho gayi hai. Hamara system abhi slow hai. Confirm hote hi hum yahan message karenge.",
        "ta": "நன்றி, உங்கள் கோரிக்கை சேமிக்கப்பட்டது. எங்கள் சிஸ்டம் இப்போது மெதுவாக உள்ளது. உறுதியானதும் இங்கே தெரிவிப்போம்.",
    },
    "already_booked": {
        "en": "Your delivery is already booked for {date}, {slot}.",
        "hi": "आपकी डिलीवरी {date}, {slot} के लिए पहले से बुक है।",
        "hinglish": "Aapki delivery {date}, {slot} ke liye pehle se book hai.",
        "ta": "உங்கள் டெலிவரி {date}, {slot} என ஏற்கனவே பதிவு செய்யப்பட்டுள்ளது.",
    },
    # Everything else
    "no_promise": {
        "en": "I cannot offer discounts or refunds here.",
        "hi": "मैं यहाँ छूट या रिफंड नहीं दे सकता।",
        "hinglish": "Main yahan discount ya refund nahi de sakta.",
        "ta": "இங்கே தள்ளுபடி அல்லது பணம் திருப்பித் தர என்னால் முடியாது.",
    },
    "no_prepaid": {
        "en": "Online payment is not available for this order. Please keep cash ready.",
        "hi": "इस ऑर्डर के लिए ऑनलाइन भुगतान उपलब्ध नहीं है। कृपया नकद तैयार रखें।",
        "hinglish": "Is order ke liye online payment available nahi hai. Please cash ready rakhein.",
        "ta": "இந்த ஆர்டருக்கு ஆன்லைன் கட்டணம் இல்லை. பணத்தைத் தயாராக வைத்திருங்கள்.",
    },
    "redirect": {
        "en": "I can only help with your parcel here.",
        "hi": "मैं यहाँ केवल आपके पार्सल में मदद कर सकता हूँ।",
        "hinglish": "Main yahan sirf aapke parcel mein help kar sakta hoon.",
        "ta": "இங்கே உங்கள் பார்சல் பற்றி மட்டுமே என்னால் உதவ முடியும்.",
    },
    "unclear": {
        "en": "Sorry, I did not understand that.",
        "hi": "माफ़ कीजिए, मैं समझ नहीं पाया।",
        "hinglish": "Sorry, main samajh nahi paya.",
        "ta": "மன்னிக்கவும், எனக்குப் புரியவில்லை.",
    },
    "close_politely": {
        "en": "Sorry for the trouble. We will not message you further about this delivery. If you need help, reply HELP and our team will contact you here.",
        "hi": "असुविधा के लिए माफ़ी। इस डिलीवरी के बारे में हम और संदेश नहीं भेजेंगे। मदद चाहिए तो HELP लिखें, हमारी टीम यहीं जवाब देगी।",
        "hinglish": "Pareshani ke liye sorry. Is delivery ke baare mein hum aur message nahi karenge. Help chahiye to HELP likhein, hamari team yahin reply karegi.",
        "ta": "சிரமத்துக்கு மன்னிக்கவும். இந்த டெலிவரி பற்றி இனி செய்தி அனுப்ப மாட்டோம். உதவி தேவைப்பட்டால் HELP என்று அனுப்புங்கள், எங்கள் குழு இங்கே பதிலளிக்கும்.",
    },
    "opted_out": {
        "en": "You will not receive any more messages from us.",
        "hi": "अब आपको हमारी ओर से कोई संदेश नहीं मिलेगा।",
        "hinglish": "Ab aapko hamari taraf se koi message nahi milega.",
        "ta": "இனி எங்களிடமிருந்து உங்களுக்குச் செய்திகள் வராது.",
    },
    "handoff": {
        "en": "I am passing this to our team. A person will reply to you here.",
        "hi": "मैं इसे हमारी टीम को भेज रहा हूँ। कोई व्यक्ति आपको यहीं जवाब देगा।",
        "hinglish": "Main ise hamari team ko bhej raha hoon. Koi team member aapko yahin reply karega.",
        "ta": "இதை எங்கள் குழுவுக்கு அனுப்புகிறேன். ஒருவர் இங்கே உங்களுக்குப் பதிலளிப்பார்.",
    },
    "thanks": {
        "en": "Thank you!",
        "hi": "धन्यवाद!",
        "hinglish": "Thank you!",
        "ta": "நன்றி!",
    },
    "reminder": {
        "en": "A quick reminder about your {brand} parcel.",
        "hi": "आपके {brand} पार्सल के बारे में एक छोटा सा रिमाइंडर।",
        "hinglish": "Aapke {brand} parcel ke baare mein ek chhota sa reminder.",
        "ta": "உங்கள் {brand} பார்சல் பற்றி ஒரு சிறிய நினைவூட்டல்.",
    },
}  # fmt: skip

# Only the wording around the facts changes with the tone. Dates, addresses, amounts and the
# rules on promises and STOP read the same for every brand.
TONES: dict[str, dict[str, dict[str, str]]] = {
    "neutral": {},
    "friendly": {
        "hello": {
            "en": "Hey {name} 👋",
            "hi": "नमस्ते {name} 👋",
            "hinglish": "Hey {name} 👋",
            "ta": "வணக்கம் {name} 👋",
        },
        "confirm_question": {
            "en": "Shall we go ahead? Just reply YES.",
            "hi": "क्या हम आगे बढ़ें? बस हाँ लिख दीजिए।",
            "hinglish": "Aage badhein? Bas HAAN likh dijiye.",
            "ta": "இப்படியே செய்யலாமா? ஆம் என்று அனுப்புங்கள் போதும்.",
        },
        "done_reattempt": {
            "en": "All set! 🎉 Your parcel is booked for {date}, {slot}. Please keep your phone reachable.",
            "hi": "हो गया! 🎉 आपका पार्सल {date}, {slot} के लिए बुक है। कृपया फ़ोन चालू रखें।",
            "hinglish": "Ho gaya! 🎉 Aapka parcel {date}, {slot} ke liye book hai. Please phone on rakhein.",
            "ta": "முடிந்தது! 🎉 உங்கள் பார்சல் {date}, {slot} என பதிவு செய்யப்பட்டது. தொலைபேசியை ஆன் செய்து வைத்திருங்கள்.",
        },
        "unclear": {
            "en": "Oops, I did not get that.",
            "hi": "अरे, मैं यह समझ नहीं पाया।",
            "hinglish": "Oops, main yeh samajh nahi paya.",
            "ta": "அச்சோ, எனக்குப் புரியவில்லை.",
        },
        "thanks": {
            "en": "Thank you! 😊",
            "hi": "धन्यवाद! 😊",
            "hinglish": "Thank you! 😊",
            "ta": "நன்றி! 😊",
        },
    },
    "formal": {
        "hello": {
            "en": "Dear {name}",
            "hi": "आदरणीय {name} जी",
            "hinglish": "Namaste {name} ji",
            "ta": "மதிப்பிற்குரிய {name}",
        },
        "confirm_question": {
            "en": "Kindly reply YES to confirm that this is correct.",
            "hi": "यदि यह सही है, तो पुष्टि के लिए कृपया हाँ लिखें।",
            "hinglish": "Agar yeh sahi hai, to kripya HAAN likhkar confirm karein.",
            "ta": "இது சரியாக இருந்தால், உறுதிசெய்ய ஆம் என்று அனுப்பவும்.",
        },
        "done_reattempt": {
            "en": "Your delivery is confirmed for {date}, {slot}. Kindly keep your phone reachable.",
            "hi": "आपकी डिलीवरी {date}, {slot} के लिए निश्चित हो गई है। कृपया अपना फ़ोन चालू रखें।",
            "hinglish": "Aapki delivery {date}, {slot} ke liye confirm ho gayi hai. Kripya apna phone on rakhein.",
            "ta": "உங்கள் டெலிவரி {date}, {slot} என உறுதி செய்யப்பட்டது. தயவுசெய்து தொலைபேசியை ஆன் செய்து வைத்திருக்கவும்.",
        },
        "unclear": {
            "en": "We apologise, we could not understand your message.",
            "hi": "क्षमा कीजिए, हम आपका संदेश समझ नहीं पाए।",
            "hinglish": "Maaf kijiye, hum aapka message samajh nahi paye.",
            "ta": "மன்னிக்கவும், உங்கள் செய்தி எங்களுக்குப் புரியவில்லை.",
        },
        "thanks": {
            "en": "Thank you for your time.",
            "hi": "आपके समय के लिए धन्यवाद।",
            "hinglish": "Aapke samay ke liye dhanyavaad.",
            "ta": "உங்கள் நேரத்திற்கு நன்றி.",
        },
    },
}  # fmt: skip

SLOT_NAMES = {
    "en": {"morning": "morning", "afternoon": "afternoon", "evening": "evening"},
    "hi": {"morning": "सुबह", "afternoon": "दोपहर", "evening": "शाम"},
    "hinglish": {"morning": "subah", "afternoon": "dopahar", "evening": "shaam"},
    "ta": {"morning": "காலை", "afternoon": "மதியம்", "evening": "மாலை"},
}
WEEKDAY_NAMES = {
    "en": "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split(),
    "hi": "सोमवार मंगलवार बुधवार गुरुवार शुक्रवार शनिवार रविवार".split(),
    "ta": "திங்கள் செவ்வாய் புதன் வியாழன் வெள்ளி சனி ஞாயிறு".split(),
}
MONTH_NAMES = {
    "en": "January February March April May June July August September October November December".split(),
    "hi": "जनवरी फ़रवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर अक्टूबर नवंबर दिसंबर".split(),
    "ta": "ஜனவரி பிப்ரவரி மார்ச் ஏப்ரல் மே ஜூன் ஜூலை ஆகஸ்ட் செப்டம்பர் அக்டோபர் நவம்பர் டிசம்பர்".split(),
}  # fmt: skip


def say(key: str, language: str, tone: str = "neutral", **values: object) -> str:
    return TONES[tone].get(key, TEXT[key])[language].format(**values)


def slot_name(slot: str, language: str) -> str:
    return SLOT_NAMES[language][slot]


def date_name(day: date, language: str) -> str:
    """For example "Saturday, 26 December"."""
    names = "en" if language == "hinglish" else language
    return f"{WEEKDAY_NAMES[names][day.weekday()]}, {day.day} {MONTH_NAMES[names][day.month - 1]}"
