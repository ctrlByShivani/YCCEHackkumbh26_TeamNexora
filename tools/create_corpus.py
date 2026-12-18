import json
from pathlib import Path

terms=['Dijkstra','eigenvalue','Kirchhoff','Big-O','recursion','acceleration','entropy','matrix','derivative','integral','probability','vector','momentum','velocity','resistance','voltage','force','enthalpy','molecule','catalyst','equilibrium','oxidation','electron','binary search','polymorphism']
prompts=[
('mr-IN','Computer Science','Dijkstra algorithm graph मध्ये shortest path कसा शोधतो?',['Dijkstra']),
('hi-IN','Maths','इस matrix का eigenvalue क्या बताता है?',['matrix','eigenvalue']),
('mr-IN','Physics','Kirchhoff चा नियम circuit मध्ये कसा वापरायचा?',['Kirchhoff']),
('hi-IN','Computer Science','इस algorithm की Big-O complexity समझाओ.',['Big-O']),
('mr-IN','Computer Science','recursion आणि iteration यात काय फरक आहे?',['recursion']),
('hi-IN','Physics','acceleration और velocity का फर्क उदाहरण से बताओ.',['acceleration','velocity']),
('mr-IN','Chemistry','entropy आणि enthalpy चा अर्थ सोप्या भाषेत सांग.',['entropy','enthalpy']),
('hi-IN','Maths','derivative से curve की slope कैसे मिलती है?',['derivative']),
('mr-IN','Maths','integral वापरून वक्राखालील क्षेत्रफळ कसे काढायचे?',['integral']),
('hi-IN','Maths','इस घटना की probability कैसे निकालेंगे?',['probability']),
('mr-IN','Maths','vector ची दिशा आणि magnitude कशी ठरवतात?',['vector']),
('hi-IN','Physics','टक्कर में momentum क्यों conserve होता है?',['momentum']),
('mr-IN','Physics','resistance वाढल्यावर current कसा बदलतो?',['resistance']),
('hi-IN','Physics','voltage और force में क्या संबंध है?',['voltage','force']),
('mr-IN','Chemistry','molecule आणि atom यात फरक काय आहे?',['molecule']),
('hi-IN','Chemistry','catalyst reaction की गति कैसे बदलता है?',['catalyst']),
('mr-IN','Chemistry','equilibrium बदलल्यावर reaction कोणत्या दिशेने जाते?',['equilibrium']),
('hi-IN','Chemistry','oxidation में electron क्यों निकलता है?',['oxidation','electron']),
('mr-IN','Computer Science','binary search ला sorted array का लागतो?',['binary search']),
('hi-IN','Computer Science','polymorphism का एक छोटा code example समझाओ.',['polymorphism']),
]
corpus={'schema_version':1,'license':'RECORDINGS NOT SUPPLIED — original prompt scripts by Anuvad AI','recording_consent':False,'noise_audio':None,'seed':20261218,'snr_db':10,'terms':terms,'utterances':[dict(id=f'u{i+1:02}',language=lang,subject=sub,text=text,terms=targets,audio=None) for i,(lang,sub,text,targets) in enumerate(prompts)]}
dest=Path(__file__).resolve().parents[1]/'evaluation/corpus.json'
dest.parent.mkdir(exist_ok=True)
dest.write_text(json.dumps(corpus,ensure_ascii=False,indent=2),encoding='utf8')
