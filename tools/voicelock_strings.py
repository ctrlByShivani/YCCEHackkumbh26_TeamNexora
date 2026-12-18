from pathlib import Path
from xml.sax.saxutils import escape
rows={
'stop_and_listen':('Stop speaking and listen','बोलणे थांबवून ऐका','बोलना रोकें और सुनें'),
'vl_title':('VoiceLock AI','VoiceLock AI','VoiceLock AI'),
'vl_subtitle':('Personalized Voice Isolation','तुमच्या आवाजासाठी वैयक्तिक फिल्टर','आपकी आवाज़ के लिए व्यक्तिगत फ़िल्टर'),
'vl_privacy':('Your encrypted voice profile stays on this phone. With your permission, 8 seconds of calibration audio stream to your configured backend for ECAPA processing in memory, then are discarded. Each protected session sends the profile to that backend in memory only. Sarvam receives filtered session speech, never the profile. This is optional speaker filtering, not biometric authentication or guaranteed isolation.', 'तुमचा एन्क्रिप्ट केलेला व्हॉइस प्रोफाइल या फोनवर राहतो. संमतीनंतर 8 सेकंदांचा आवाज तुमच्या बॅकएंडवर फक्त मेमरीमध्ये ECAPA प्रक्रियेसाठी जातो आणि नंतर हटवला जातो. प्रत्येक संरक्षित सत्रासाठी प्रोफाइल बॅकएंडच्या मेमरीमध्ये पाठवला जातो. Sarvam ला फक्त फिल्टर केलेले सत्रातील बोलणे जाते. ही ऐच्छिक सुविधा आहे; ओळख प्रमाणीकरण किंवा पूर्ण विलगीकरणाची हमी नाही.', 'एन्क्रिप्टेड वॉइस प्रोफ़ाइल इस फ़ोन पर रहता है। सहमति पर 8 सेकंड की आवाज़ आपके बैकएंड की मेमोरी में ECAPA प्रोसेसिंग के लिए जाती है, फिर मिटा दी जाती है। हर सुरक्षित सत्र में प्रोफ़ाइल उसी बैकएंड की मेमोरी में भेजा जाता है। Sarvam को केवल फ़िल्टर किया गया सत्र का ऑडियो मिलता है। यह वैकल्पिक फ़िल्टर है; पहचान प्रमाणीकरण या पूर्ण अलगाव की गारंटी नहीं।'),
'vl_consent':('I consent to creating this voice profile and the temporary backend processing described above.','वरील तात्पुरती प्रक्रिया आणि व्हॉइस प्रोफाइल तयार करण्यास माझी संमती आहे.','मैं वॉइस प्रोफ़ाइल बनाने और ऊपर बताई गई अस्थायी बैकएंड प्रोसेसिंग की सहमति देता/देती हूँ।'),
'vl_guardian':('I am 18 or older, or I am the parent/guardian present and explicitly consent for this learner.','मी 18 वर्षांवरील आहे किंवा या विद्यार्थ्याचे उपस्थित पालक असून स्पष्ट संमती देत आहे.','मैं 18 वर्ष या अधिक का/की हूँ, या मैं उपस्थित अभिभावक हूँ और इस विद्यार्थी के लिए स्पष्ट सहमति देता/देती हूँ।'),
'vl_calibrate':('Calibrate voice · 8 seconds','आवाज कॅलिब्रेट करा · 8 सेकंद','आवाज़ कैलिब्रेट करें · 8 सेकंड'),
'vl_recalibrate':('Recalibrate voice','आवाज पुन्हा कॅलिब्रेट करा','आवाज़ फिर कैलिब्रेट करें'),
'vl_instructions':('Find a quiet space. Only you should speak. Hold the phone comfortably nearby and explain a familiar topic naturally for 8 seconds. Inconsistent or noisy samples may be rejected. Calibration ends if the app leaves the foreground.','शांत जागेत जा. फक्त तुम्ही बोला. फोन जवळ ठेवून 8 सेकंद एखादा परिचित विषय सहजपणे समजावून सांगा. गोंगाट किंवा विसंगत नमुने नाकारले जाऊ शकतात. अॅप सोडल्यास कॅलिब्रेशन थांबते.','शांत जगह चुनें। केवल आप बोलें। फ़ोन पास रखकर 8 सेकंड किसी परिचित विषय को स्वाभाविक तरीके से समझाएँ। शोर वाले या असंगत नमूने अस्वीकार हो सकते हैं। ऐप छोड़ने पर कैलिब्रेशन बंद हो जाता है।'),
'vl_saved':('Encrypted voice profile saved','एन्क्रिप्टेड व्हॉइस प्रोफाइल जतन झाला','एन्क्रिप्टेड वॉइस प्रोफ़ाइल सेव हो गया'),
'vl_none':('No voice profile yet','अद्याप व्हॉइस प्रोफाइल नाही','अभी वॉइस प्रोफ़ाइल नहीं है'),
'vl_delete':('Delete voice profile','व्हॉइस प्रोफाइल हटवा','वॉइस प्रोफ़ाइल मिटाएँ'),
'vl_delete_body':('Delete the encrypted profile and its device key? This also ends any active classroom.','एन्क्रिप्टेड प्रोफाइल आणि त्याची की हटवायची? सुरू असलेले सत्रही संपेल.','एन्क्रिप्टेड प्रोफ़ाइल और उसकी डिवाइस की मिटाएँ? सक्रिय सत्र भी समाप्त होगा।'),
'vl_balanced':('Balanced','संतुलित','संतुलित'),
'vl_strict':('Strict','कडक','सख्त'),
'vl_open':('Open Conversation','खुले संभाषण','खुली बातचीत'),
'vl_modes':('Balanced is the default. Strict raises the acceptance threshold and may miss quiet speech. Open Conversation deliberately allows multiple speakers. Changes apply to the next classroom.','संतुलित हा मूलभूत पर्याय आहे. कडक मोडमध्ये हलके बोलणे सुटू शकते. खुले संभाषण अनेक वक्त्यांना परवानगी देते. बदल पुढील सत्रात लागू होतील.','संतुलित डिफ़ॉल्ट है। सख्त मोड में धीमी आवाज़ छूट सकती है। खुली बातचीत कई वक्ताओं को अनुमति देती है। बदलाव अगले सत्र में लागू होंगे।'),
'vl_sensitivity':('Voice isolation sensitivity','आवाज विलगीकरण संवेदनशीलता','आवाज़ अलगाव संवेदनशीलता'),
'vl_sensitivity_note':('Left: easier acceptance. Right: stronger rejection. Enrollment-derived thresholds still need real testing with other speakers.','डावीकडे: सहज स्वीकार. उजवीकडे: अधिक कडक फिल्टर. इतर वक्त्यांसोबत प्रत्यक्ष तपासणी आवश्यक आहे.','बायाँ: आसानी से स्वीकार। दायाँ: अधिक सख्त फ़िल्टर। दूसरे वक्ताओं के साथ वास्तविक परीक्षण अभी ज़रूरी है।'),
'vl_noise':('Noise suppression','गोंगाट कमी करणे','शोर कम करना'),
'vl_noise_standard':('WebRTC standard','WebRTC मानक','WebRTC मानक'),
'vl_noise_off':('Off · diagnostic only','बंद · तपासणीसाठी','बंद · जाँच के लिए'),
'vl_active':('VoiceLock active','VoiceLock सक्रिय','VoiceLock सक्रिय'),
'vl_listening':('Listening to you','तुमचे ऐकत आहे','आपको सुन रहा है'),
'vl_filtered':('Background speech filtered','पार्श्वभूमीतील बोलणे फिल्टर झाले','पीछे की बातचीत फ़िल्टर हुई'),
'vl_unclear':('Voice unclear · try speaking again','आवाज अस्पष्ट · पुन्हा बोला','आवाज़ अस्पष्ट · फिर बोलें'),
'vl_recalibrate_recommended':('Recalibration recommended · try a quiet room','पुन्हा कॅलिब्रेशन सुचवले आहे · शांत जागेत करा','फिर से कैलिब्रेशन अनुशंसित · शांत जगह आज़माएँ'),
'vl_level':('Learning level','अभ्यासाची पातळी','पढ़ाई का स्तर'),
'vl_school':('School','शालेय','स्कूल'),
'vl_secondary':('Secondary / college','माध्यमिक / महाविद्यालय','माध्यमिक / कॉलेज'),
'vl_university':('University','विद्यापीठ','विश्वविद्यालय'),
}
root=Path(__file__).resolve().parents[1]/'android/app/src/main/res'
for i,folder in enumerate(['values','values-mr','values-hi']):
    (root/folder/'voicelock.xml').write_text('<resources>\n'+ '\n'.join(f'<string name="{k}">{escape(v[i]).replace(chr(39),chr(92)+chr(39))}</string>' for k,v in rows.items())+'\n</resources>\n',encoding='utf8')
