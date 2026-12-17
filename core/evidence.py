"""الدليل العلمي لأبعاد: الأساس البحثي لكل أداة في المنصة، مع المراجع.

يظهر حسب الباقة:
- الباقة المجانية (انطلاقة): نسخة مختصرة لكل محور (فكرة واحدة + مرجع رئيسي)، والتفاصيل مقفلة.
- باقي الباقات (ميزة ``evidence_full``): المبادئ، وكيف تطبّقها أبعاد، والمعايير، وكل المراجع بصيغة APA.

قواعد عند التعديل:
- كل مرجع يجب أن يكون منشوراً فعلاً ويمكن التحقق منه. لا تضف مرجعاً لم تتأكد منه.
- لا تدّعِ أن أبعاد نفسها خضعت لدراسة أو أنها «تحقق نتائج»؛ الدليل يشرح الأساس العلمي للإجراءات التي تدعمها.
- لا تذكر مزوّد الاستضافة أو التقنيات أو تفاصيل الحماية.
"""
from urllib.parse import quote_plus

# ------------------------------------------------------------------ المراجع (APA 7)
REFS = {
    "baer1968": "Baer, D. M., Wolf, M. M., & Risley, T. R. (1968). Some current dimensions of applied behavior analysis. "
                "*Journal of Applied Behavior Analysis, 1*(1), 91–97.",
    "cooper2020": "Cooper, J. O., Heron, T. E., & Heward, W. L. (2020). *Applied behavior analysis* (3rd ed.). Pearson.",
    "bacb2020": "Behavior Analyst Certification Board. (2020). *Ethics code for behavior analysts*. BACB.",
    "nac2015": "National Autism Center. (2015). *Findings and conclusions: National Standards Project, phase 2*. National Autism Center.",
    "steinbrenner2020": "Steinbrenner, J. R., Hume, K., Odom, S. L., Morin, K. L., Nowell, S. W., Tomaszewski, B., Szendrey, S., "
                        "McIntyre, N. S., Yücesoy-Özkan, S., & Savage, M. N. (2020). *Evidence-based practices for children, youth, "
                        "and young adults with autism*. The University of North Carolina at Chapel Hill, Frank Porter Graham Child "
                        "Development Institute, National Clearinghouse on Autism Evidence and Practice Review Team.",
    "kazdin2011": "Kazdin, A. E. (2011). *Single-case research designs: Methods for clinical and applied settings* (2nd ed.). "
                  "Oxford University Press.",
    "kratochwill2010": "Kratochwill, T. R., Hitchcock, J., Horner, R. H., Levin, J. R., Odom, S. L., Rindskopf, D. M., & Shadish, W. R. "
                       "(2010). *Single-case designs technical documentation*. What Works Clearinghouse.",
    "fisher2003": "Fisher, W. W., Kelley, M. E., & Lomas, J. E. (2003). Visual aids and structured criteria for improving visual "
                  "inspection and interpretation of single-case designs. *Journal of Applied Behavior Analysis, 36*(3), 387–406.",
    "wolery1988": "Wolery, M., Bailey, D. B., & Sugai, G. M. (1988). *Effective teaching: Principles and procedures of applied "
                  "behavior analysis with exceptional students*. Allyn & Bacon.",
    "bailey2018": "Bailey, J. S., & Burch, M. R. (2018). *Research methods in applied behavior analysis* (2nd ed.). Routledge.",
    "mudford2009": "Mudford, O. C., Taylor, S. A., & Martin, N. T. (2009). Continuous recording and interobserver agreement "
                   "algorithms reported in the Journal of Applied Behavior Analysis (1995–2005). *Journal of Applied Behavior "
                   "Analysis, 42*(1), 165–169.",
    "sundberg2008": "Sundberg, M. L. (2008). *Verbal Behavior Milestones Assessment and Placement Program: The VB-MAPP*. AVB Press.",
    "partington2006": "Partington, J. W. (2006). *The Assessment of Basic Language and Learning Skills–Revised (ABLLS-R)*. "
                      "Behavior Analysts, Inc.",
    "slocum2011": "Slocum, S. K., & Tiger, J. H. (2011). An assessment of the efficiency of and child preference for forward and "
                  "backward chaining. *Journal of Applied Behavior Analysis, 44*(4), 793–805.",
    "fisher1992": "Fisher, W., Piazza, C. C., Bowman, L. G., Hagopian, L. P., Owens, J. C., & Slevin, I. (1992). A comparison of "
                  "two approaches for identifying reinforcers for persons with severe and profound disabilities. *Journal of "
                  "Applied Behavior Analysis, 25*(2), 491–498.",
    "deleon1996": "DeLeon, I. G., & Iwata, B. A. (1996). Evaluation of a multiple-stimulus presentation format for assessing "
                  "reinforcer preferences. *Journal of Applied Behavior Analysis, 29*(4), 519–533.",
    "fisher1996": "Fisher, W. W., Piazza, C. C., Bowman, L. G., & Amari, A. (1996). Integrating caregiver report with a systematic "
                  "choice assessment to enhance reinforcer identification. *American Journal on Mental Retardation, 101*(1), 15–25.",
    "iwata1994": "Iwata, B. A., Dorsey, M. F., Slifer, K. J., Bauman, K. E., & Richman, G. S. (1994). Toward a functional analysis "
                 "of self-injury. *Journal of Applied Behavior Analysis, 27*(2), 197–209.",
    "hanley2003": "Hanley, G. P., Iwata, B. A., & McCord, B. E. (2003). Functional analysis of problem behavior: A review. "
                  "*Journal of Applied Behavior Analysis, 36*(2), 147–185.",
    "hanley2014": "Hanley, G. P., Jin, C. S., Vanselow, N. R., & Hanratty, L. A. (2014). Producing meaningful improvements in problem "
                  "behavior of children with autism via synthesized analyses and treatments. *Journal of Applied Behavior "
                  "Analysis, 47*(1), 16–36.",
    "carr1985": "Carr, E. G., & Durand, V. M. (1985). Reducing behavior problems through functional communication training. "
                "*Journal of Applied Behavior Analysis, 18*(2), 111–126.",
    "hackenberg2009": "Hackenberg, T. D. (2009). Token reinforcement: A review and analysis. *Journal of the Experimental Analysis "
                      "of Behavior, 91*(2), 257–286.",
    "kazdin1977": "Kazdin, A. E. (1977). *The token economy: A review and evaluation*. Plenum Press.",
    "premack1959": "Premack, D. (1959). Toward empirical behavior laws: I. Positive reinforcement. *Psychological Review, 66*(4), "
                   "219–233.",
    "stokes1977": "Stokes, T. F., & Baer, D. M. (1977). An implicit technology of generalization. *Journal of Applied Behavior "
                  "Analysis, 10*(2), 349–367.",
    "bearss2015": "Bearss, K., Johnson, C., Smith, T., Lecavalier, L., Swiezy, N., Aman, M., … Scahill, L. (2015). Effect of parent "
                  "training vs parent education on behavioral problems in children with autism spectrum disorder: A randomized "
                  "clinical trial. *JAMA, 313*(15), 1524–1533.",
    "fryling2012": "Fryling, M. J., Wallace, M. D., & Yassine, J. N. (2012). Impact of treatment integrity on intervention "
                   "effectiveness. *Journal of Applied Behavior Analysis, 45*(2), 449–453.",
    "brand2019": "Brand, D., Henley, A. J., DiGennaro Reed, F. D., Gray, E., & Crabbs, B. (2019). A review of published studies "
                 "involving parametric manipulations of treatment integrity. *Journal of Behavioral Education, 28*(1), 1–26.",
    "alvero2001": "Alvero, A. M., Bucklin, B. R., & Austin, J. (2001). An objective review of the effectiveness and essential "
                  "characteristics of performance feedback in organizational settings (1985–1998). *Journal of Organizational "
                  "Behavior Management, 21*(1), 3–29.",
    "parsons2012": "Parsons, M. B., Rollyson, J. H., & Reid, D. H. (2012). Evidence-based staff training: A guide for practitioners. "
                   "*Behavior Analysis in Practice, 5*(2), 2–11.",
    "sarokoff2004": "Sarokoff, R. A., & Sturmey, P. (2004). The effects of behavioral skills training on staff implementation of "
                    "discrete-trial teaching. *Journal of Applied Behavior Analysis, 37*(4), 535–538.",
    "sellers2016": "Sellers, T. P., Valentino, A. L., & LeBlanc, L. A. (2016). Recommended practices for individual supervision of "
                   "aspiring behavior analysts. *Behavior Analysis in Practice, 9*(4), 274–286.",
    "carr2013": "Carr, J. E., Wilder, D. A., Majdalany, L., Mathisen, D., & Strain, L. A. (2013). An assessment-based solution to a "
                "human-service employee performance problem: An initial evaluation of the Performance Diagnostic Checklist–Human "
                "Services. *Behavior Analysis in Practice, 6*(1), 16–32.",
    "daniels2014": "Daniels, A. C., & Bailey, J. S. (2014). *Performance management: Changing behavior that drives organizational "
                   "effectiveness* (5th ed.). Aubrey Daniels International.",
    "diener2009": "Diener, L. H., McGee, H. M., & Miguel, C. F. (2009). An integrated approach for conducting a behavioral systems "
                  "analysis. *Journal of Organizational Behavior Management, 29*(2), 108–135.",
}

# ------------------------------------------------------------------ المحاور
# feature: ميزة الباقة للأداة المرتبطة (لعرض «الأداة متاحة في باقتك» أو «من باقة كذا»)
# brief: ما يظهر في النسخة المختصرة. key_ref: المرجع الذي يظهر في المختصرة.
TOPICS = [
    {
        "key": "foundation", "icon": "🧭", "title": "لماذا تحليل السلوك التطبيقي؟", "feature": "",
        "brief": "تُصنَّف التدخلات المبنية على مبادئ تحليل السلوك التطبيقي (ABA) ضمن الممارسات المثبتة علمياً في المراجعات "
                 "المنهجية الكبرى لتدخلات التوحد، وأبعاد مبنية لتطبيق هذه المبادئ وتوثيقها يومياً.",
        "key_ref": "steinbrenner2020",
        "principles": [
            "حدّد Baer وزملاؤه (1968) سبع سمات للعلم التطبيقي: تطبيقي، سلوكي، تحليلي، تقني، منظّم مفاهيمياً، فعّال، وقابل للتعميم.",
            "راجع مشروع المعايير الوطنية (National Autism Center) ومراجعة جامعة نورث كارولينا (2020) آلاف الدراسات، وصنّفا "
            "معظم الممارسات السلوكية (التعزيز، التلقين، تحليل المهمة، التدريب على التواصل الوظيفي، النمذجة…) ضمن الممارسات المثبتة.",
            "القاسم المشترك بين هذه الممارسات: هدف معرّف إجرائياً، وقياس مباشر متكرر، وقرارات تُبنى على البيانات لا على الانطباع.",
        ],
        "in_abaad": [
            "كل هدف في الخطة يُكتب بتعريف إجرائي ومعيار إتقان قابل للقياس.",
            "كل أداة في المنصة تخدم واحدة من هذه السمات: القياس، أو التحليل، أو التطبيق الدقيق، أو التعميم.",
            "توسّع المنصة لتشمل النطق والعلاج الوظيفي والطبيعي يقوم على المبدأ نفسه: متابعة التقدم بقياس متكرر لكل طفل.",
        ],
        "standards": [],
        "refs": ["baer1968", "nac2015", "steinbrenner2020", "cooper2020"],
    },
    {
        "key": "measurement", "icon": "📏", "title": "القياس المباشر المتكرر", "feature": "live_session",
        "brief": "القرار السريري الجيد يحتاج بيانات تُجمع مباشرة أثناء الجلسة وبشكل متكرر، وهذا أساس «الجلسة الحية» في أبعاد.",
        "key_ref": "cooper2020",
        "principles": [
            "القياس المباشر للسلوك المستهدف أدق من الاستنتاج أو الاستبيان أو التذكّر بعد الجلسة.",
            "تكرار القياس عبر الجلسات يُظهر الاتجاه والتذبذب، وهو ما يسمح بالحكم على أثر التدخل.",
            "اختيار أبعاد القياس المناسبة للسلوك: التكرار/المعدل، المدة، الكمون، نسبة المحاولات الصحيحة، ومستوى التلقين.",
            "مدونة أخلاقيات BACB تُلزم المختص بجمع البيانات واستخدامها لتقييم البرنامج وتعديله.",
        ],
        "in_abaad": [
            "الجلسة الحية تسجّل كل محاولة لحظة حدوثها (صحيح، خطأ، مستوى التلقين)، وتحسب النسبة تلقائياً.",
            "طرق تسجيل للسلوك تناسب طبيعته: التكرار، والمدة، والفواصل الزمنية، والعيّنة اللحظية.",
            "ملاحظة الجلسة التلقائية تُبنى من البيانات المسجلة نفسها، فيبقى التوثيق مطابقاً لما حدث.",
        ],
        "standards": ["تعريف إجرائي لكل هدف وسلوك قبل بدء القياس.", "تسجيل البيانات في الجلسة نفسها لا بعدها."],
        "refs": ["cooper2020", "baer1968", "bacb2020"],
    },
    {
        "key": "visual", "icon": "📈", "title": "التحليل البصري للرسوم البيانية", "feature": "charts",
        "brief": "التحليل البصري للبيانات المرسومة هو الطريقة المعتمدة في تصاميم الحالة الفردية للحكم على التقدم وأثر التدخل.",
        "key_ref": "kazdin2011",
        "principles": [
            "يُحكم على البيانات من خلال: المستوى، والاتجاه، والتذبذب، وفورية الأثر، والتداخل بين المراحل.",
            "خطوط تغيير المرحلة (بداية تدخل أو تعديله) ضرورية لربط التغير بالإجراء.",
            "أظهر Fisher وزملاؤه (2003) أن المعايير المنظمة وخطوط الاتجاه المساعدة ترفع دقة الحكم البصري واتفاق المحللين.",
            "معايير What Works Clearinghouse تشترط بيانات كافية في كل مرحلة للحكم على وجود أثر.",
        ],
        "in_abaad": [
            "رسم بياني لكل هدف وسلوك يتحدث تلقائياً بعد كل جلسة.",
            "خطوط تغيير المرحلة (خط الأساس، التدريب، المحافظة) وعلامات الأحداث مثل تعديل الإجراء تظهر على الرسم نفسه.",
            "صفحة «متابعة التقدم» تجمع الأهداف التي تحتاج نظرة المشرف.",
        ],
        "standards": ["ثلاث نقاط بيانات على الأقل قبل الحكم على الاتجاه، وخمس نقاط أفضل لكل مرحلة."],
        "refs": ["kazdin2011", "kratochwill2010", "fisher2003", "cooper2020"],
    },
    {
        "key": "decisions", "icon": "🧮", "title": "قواعد القرار المبنية على البيانات", "feature": "decision_rules",
        "brief": "قواعد قرار مكتوبة مسبقاً (متى نتقدم، متى نعدّل، متى نغيّر الإجراء) تقلّل التأخير والاجتهاد الشخصي في تعديل الخطط.",
        "key_ref": "wolery1988",
        "principles": [
            "البيانات وحدها لا تكفي؛ تحتاج قواعد واضحة تحوّلها إلى قرار في الوقت المناسب.",
            "من القرارات الشائعة: الانتقال للهدف التالي عند بلوغ معيار الإتقان، وتعديل التلقين عند الركود، "
            "ومراجعة الإجراء عند تراجع الأداء أو ثباته عدة جلسات.",
            "المعايير المنظمة للتحليل البصري (Fisher وزملاؤه، 2003) تجعل القرار متسقاً بين الأخصائيين.",
        ],
        "in_abaad": [
            "صفحة «قرارات مقترحة» تقرأ بيانات كل هدف وتقترح: إتقان، ركود، تراجع، أو اعتماد مفرط على التلقين.",
            "القرار النهائي دائماً للأخصائي أو المشرف؛ المنصة تنبّه ولا تقرر نيابة عنه.",
        ],
        "standards": ["معيار إتقان واضح لكل هدف (مثلاً 80% فأكثر في ثلاث جلسات متتالية) يحدده الفريق."],
        "refs": ["wolery1988", "fisher2003", "cooper2020"],
    },
    {
        "key": "ioa", "icon": "👥", "title": "اتفاق الملاحظين (IOA)", "feature": "ioa",
        "brief": "قياس الاتفاق بين ملاحظَين مستقلَّين هو المؤشر المعتمد على موثوقية البيانات، وبدونه لا يمكن الوثوق بالرسوم البيانية.",
        "key_ref": "cooper2020",
        "principles": [
            "يسجل مراقب ثانٍ الجلسة نفسها بشكل مستقل، ثم تُحسب نسبة الاتفاق.",
            "تختلف طريقة الحساب حسب نوع البيانات: محاولة بمحاولة، فاصل بفاصل، العدد الكلي، أو المدة.",
            "انخفاض الاتفاق يشير غالباً إلى تعريف سلوك غير واضح أو حاجة لإعادة تدريب على التسجيل.",
        ],
        "in_abaad": [
            "تبويب «اتفاق المراقبين» في ملف الطفل يحسب الاتفاق بالطرق الأربع وينبّه إذا قلّ عن 80%.",
            "صفحة المشرف تعرض نسبة الجلسات المقاسة ومتوسط الاتفاق لكل عضو في الفريق.",
        ],
        "standards": ["اتفاق 80% فأكثر.", "قياس الاتفاق في 20% على الأقل من الجلسات، ويُفضَّل 25–33%."],
        "refs": ["cooper2020", "bailey2018", "mudford2009"],
    },
    {
        "key": "assessment", "icon": "🧩", "title": "التقييم المرجعي بالمنهج وتحليل المهمة", "feature": "assessment",
        "brief": "تُبنى الأهداف من تقييم مهارات منظم حسب المراحل النمائية، وتُعلَّم المهارات المركبة بتقسيمها إلى خطوات (تحليل المهمة).",
        "key_ref": "cooper2020",
        "principles": [
            "التقييم المرجعي بالمنهج يحدد ما يتقنه الطفل وما يليه مباشرة، فتأتي الأهداف مناسبة لمستواه.",
            "أدوات مثل VB-MAPP وABLLS-R رسّخت هذا المنطق في برامج التوحد.",
            "تحليل المهمة يقسم المهارة إلى خطوات تُعلَّم بالتسلسل الأمامي أو الخلفي أو المهمة كاملة؛ وقارن Slocum وTiger (2011) "
            "بين التسلسلين الأمامي والخلفي ووجدا كليهما فعّالاً، مع اختلاف الكفاءة من طفل لآخر.",
        ],
        "in_abaad": [
            "بنك مهارات مرتب حسب المجالات والأعمار يُبنى منه التقييم والخطة.",
            "أهداف تحليل المهمة تُرتَّب بتسلسل كلي أو أمامي أو خلفي، وتُسجَّل كل خطوة: مستقل، بتلقين، أو لم ينفذ.",
            "بنك المهارات في أبعاد مستقل، وليس نسخة من أي أداة تقييم تجارية.",
        ],
        "standards": [],
        "refs": ["cooper2020", "sundberg2008", "partington2006", "slocum2011"],
    },
    {
        "key": "preference", "icon": "⭐", "title": "تقييم التفضيلات والمعززات", "feature": "assessment",
        "brief": "التعزيز الفعّال يبدأ بتحديد ما يفضّله الطفل فعلاً بتقييم منظم، لا بالتخمين.",
        "key_ref": "deleon1996",
        "principles": [
            "سؤال الأسرة بأداة منظمة (مثل RAISD) ثم التحقق بتقييم اختيار مباشر يعطي معززات أدق من أحدهما وحده.",
            "تقييم المحفزات المتعددة دون إعادة (MSWO) سريع ويرتب التفضيلات بموثوقية جيدة.",
            "التفضيلات تتغير، فإعادة التقييم دورياً جزء من الممارسة الجيدة.",
        ],
        "in_abaad": [
            "تبويب «تقييم التفضيلات» يبدأ بمقابلة ولي الأمر (أو استبيان المفضلات من بوابته)، ثم ترتيب العناصر بـMSWO، "
            "مع طرق أخرى: العرض الزوجي، والعمل الحر، والعرض المفرد، والنسبة المتصاعدة.",
            "العنصر عالي التفضيل يُضاف بضغطة إلى لوحة التعزيز في الجلسة الحية.",
            "تنبّه لوحة المركز إلى الأطفال الذين مضى على آخر تقييم تفضيلات لهم أكثر من شهر.",
        ],
        "standards": [],
        "refs": ["fisher1996", "fisher1992", "deleon1996"],
    },
    {
        "key": "behavior", "icon": "🎯", "title": "التقييم الوظيفي وخطة خفض المشكلات السلوكية", "feature": "behavior",
        "brief": "علاج المشكلة السلوكية يبدأ بفهم وظيفتها (لماذا تحدث)، ثم تعليم سلوك بديل يحقق الوظيفة نفسها.",
        "key_ref": "hanley2003",
        "principles": [
            "أسس Iwata وزملاؤه منهج التحليل الوظيفي التجريبي، وراجع Hanley وزملاؤه (2003) مئات التطبيقات له.",
            "الوظائف الشائعة: الانتباه، الهروب من المطالب، الحصول على شيء محسوس، والتعزيز الذاتي.",
            "التدريب على التواصل الوظيفي (Carr وDurand، 1985) يعلّم الطفل طلب ما يريد بطريقة مقبولة بدل السلوك المشكل.",
            "النهج الحديث (Hanley وزملاؤه، 2014) يجمع مقابلة الأسرة والتحليل المركّب لعلاج أسرع وأكثر أماناً.",
        ],
        "in_abaad": [
            "تسجيل قبل التدخل (خط الأساس) وبعده، بالتكرار أو المدة أو الفواصل الجزئية/الكلية أو العيّنة اللحظية.",
            "من تسجيلات ABC يستنتج أبعاد الوظيفة المرجّحة، ويمكن دعمها باستبيان وظيفي.",
            "خطة خفض المشكلات السلوكية تعرض أولاً تدخلات «مكتبة التدخلات» المناسبة للوظيفة، ويعدّلها الأخصائي لكل طفل.",
        ],
        "standards": ["لا تُعتمد خطة خفض سلوك دون فرضية وظيفية موثقة."],
        "refs": ["iwata1994", "hanley2003", "hanley2014", "carr1985"],
    },
    {
        "key": "session_tools", "icon": "🪙", "title": "لوحة التعزيز الرمزي و«أولاً/ثم»", "feature": "session_tools",
        "brief": "التعزيز الرمزي و«أولاً/ثم» من أكثر الإجراءات دراسة لزيادة التعاون والدافعية في الجلسة.",
        "key_ref": "hackenberg2009",
        "principles": [
            "الرموز معززات شرطية تُستبدل لاحقاً بمعزز مفضل، فتسمح بتعزيز فوري دون مقاطعة التعلم.",
            "قاعدة Premack: نشاط مفضل يأتي بعد نشاط أقل تفضيلاً يزيد احتمال أداء الأول.",
            "يُبنى النظام بالتدريج: عدد قليل من الرموز أولاً ثم زيادة المطلوب مع التقدم.",
        ],
        "in_abaad": [
            "لوحة رموز ولوحة «أولاً/ثم» على الشاشة أثناء الجلسة، مرتبطة بمعززات الطفل.",
        ],
        "standards": [],
        "refs": ["hackenberg2009", "kazdin1977", "premack1959"],
    },
    {
        "key": "generalization", "icon": "🔁", "title": "الاحتفاظ والتعميم", "feature": "maintenance",
        "brief": "المهارة لا تُعدّ متعلمة حتى تستمر بعد التدريب وتظهر مع أشخاص وأماكن ومواد مختلفة.",
        "key_ref": "stokes1977",
        "principles": [
            "حذّر Stokes وBaer (1977) من «التدريب ثم الأمل»، واقترحا التخطيط للتعميم منذ البداية.",
            "من أساليب التعميم: التدريب بأمثلة متعددة، وتنويع المدربين والأماكن، واستخدام معززات طبيعية.",
            "اختبارات الاحتفاظ الدورية بعد الإتقان تكشف المهارات التي تحتاج مراجعة.",
        ],
        "in_abaad": [
            "بعد إتقان الهدف يُختبر بلا تلقين بعد أسبوعين وشهر وثلاثة أشهر (الاحتفاظ).",
            "ويُختبر مع شخص أو مكان أو أدوات مختلفة (التعميم)، والنجاح هو بلوغ نسبة إتقان الهدف نفسها.",
        ],
        "standards": [],
        "refs": ["stokes1977", "cooper2020"],
    },
    {
        "key": "family", "icon": "🏠", "title": "إشراك الأسرة وتدريبها", "feature": "parent_portal",
        "brief": "تدريب الأسرة على الإجراءات السلوكية يحسّن سلوك الطفل أكثر من التثقيف العام وحده، حسب تجربة عشوائية محكمة.",
        "key_ref": "bearss2015",
        "principles": [
            "في تجربة Bearss وزملائه (2015)، خفّض تدريب الوالدين المنظم المشكلات السلوكية أكثر من برنامج تثقيفي للوالدين.",
            "استمرار التدريب في البيت يدعم التعميم والاحتفاظ.",
            "التقارير الواضحة للأسرة جزء من الشفافية والشراكة في القرار.",
        ],
        "in_abaad": [
            "بوابة ولي الأمر تعرض تقدم الطفل والتقارير بلغة مبسطة.",
            "تدريب الأسرة وتسجيل تطبيقها في البيت.",
        ],
        "standards": [],
        "refs": ["bearss2015", "stokes1977"],
    },
    {
        "key": "integrity", "icon": "✅", "title": "سلامة تطبيق الإجراءات والتغذية الراجعة", "feature": "integrity",
        "brief": "فعالية الخطة تعتمد على تطبيقها كما كُتبت؛ وانخفاض سلامة التطبيق يضعف نتائج الطفل.",
        "key_ref": "fryling2012",
        "principles": [
            "راجع Fryling وزملاؤه (2012) وBrand وزملاؤه (2019) الدراسات التي غيّرت مستوى سلامة التطبيق عمداً، وظهر أن الأخطاء "
            "تؤثر في النتائج.",
            "قياس سلامة التطبيق يكون بقائمة بنود لكل إجراء يُلاحظ فيها المشرف التطبيق الفعلي.",
            "التغذية الراجعة من أكثر أدوات إدارة الأداء دعماً بالأدلة، وتكون أقوى حين تكون فورية ومحددة ومن مصدر مباشر "
            "(Alvero وزملاؤه، 2001).",
        ],
        "in_abaad": [
            "قوائم بنود جاهزة لكل إجراء، وتغذية راجعة فورية بعد الملاحظة.",
            "كل موظف يرى ملاحظاته في «أدائي» مقارنةً بأدائه السابق فقط.",
        ],
        "standards": ["يستهدف كثير من الممارسين سلامة تطبيق 90% فأكثر، ويحدد المركز معياره."],
        "refs": ["fryling2012", "brand2019", "alvero2001"],
    },
    {
        "key": "bst", "icon": "🎓", "title": "التدريب على المهارات السلوكية (BST) وتقييم الكفاءة", "feature": "bst",
        "brief": "تدريب الموظفين بأربع مراحل (شرح، نمذجة، تدريب عملي، تغذية راجعة) حتى معيار أداء هو الطريقة المثبتة لتدريب الفرق.",
        "key_ref": "parsons2012",
        "principles": [
            "المراحل الأربع: تعليمات مكتوبة وشفهية، ثم نمذجة، ثم تمرين، ثم تغذية راجعة، وتكرار حتى الإتقان.",
            "أظهر Sarokoff وSturmey (2004) ارتفاعاً كبيراً في دقة تطبيق التعليم بالمحاولات المنفصلة بعد BST.",
            "التدريب يُقاس بأداء المتدرب الفعلي لا بحضوره أو بنجاحه في اختبار نظري.",
        ],
        "in_abaad": [
            "وحدات تدريب بأربع مراحل تُسجَّل فيها محاولات المتدرب حتى بلوغ معيار الإتقان.",
            "تقييم كفاءة الأخصائيين بقوائم مهارات تُراجع دورياً.",
        ],
        "standards": [],
        "refs": ["parsons2012", "sarokoff2004"],
    },
    {
        "key": "supervision", "icon": "🗂️", "title": "الإشراف المهني", "feature": "supervision",
        "brief": "الإشراف المنتظم والموثق يحمي جودة الخدمة ويطوّر الأخصائي، وتحدد له جهات الاعتماد المهنية متطلبات واضحة.",
        "key_ref": "sellers2016",
        "principles": [
            "قدّم Sellers وزملاؤه (2016) ممارسات موصى بها: علاقة إشراف واضحة التوقعات، وأهداف قابلة للقياس، وتقييم دوري.",
            "مدونة أخلاقيات BACB تفرد قسماً لمسؤوليات المشرف وتوثيق الإشراف.",
            "تشترط جهات الاعتماد حداً أدنى من الإشراف نسبةً إلى ساعات الخدمة المباشرة.",
        ],
        "in_abaad": [
            "سجل الإشراف يحسب نسبته من ساعات الخدمة، ويوقّعه الموظف.",
        ],
        "standards": ["راجع متطلبات جهة الاعتماد المعنية لكل فئة وظيفية (مثلاً نسبة 5% من ساعات الخدمة لفنيي السلوك المسجلين)."],
        "refs": ["sellers2016", "bacb2020"],
    },
    {
        "key": "obm", "icon": "🏢", "title": "إدارة السلوك التنظيمي (OBM)", "feature": "scorecard",
        "brief": "مبادئ تحليل السلوك نفسها تُطبَّق على أداء الفريق: قياس واضح، وتشخيص أسباب الأداء، وتعديل البيئة قبل لوم الفرد.",
        "key_ref": "carr2013",
        "principles": [
            "قائمة تشخيص الأداء في الخدمات الإنسانية (PDC-HS) تحدد هل السبب في التدريب، أم الأدوات والموارد، أم التعليمات، "
            "أم النتائج المترتبة، وتوجّه الحل المناسب (Carr وزملاؤه، 2013).",
            "بطاقات الأداء والتغذية الراجعة البيانية والتعزيز الإيجابي ركائز إدارة الأداء (Daniels وBailey، 2014).",
            "تحليل الأنظمة السلوكية ينظر إلى المركز كنظام مترابط يؤثر كل جزء فيه في الآخر (Diener وزملاؤه، 2009).",
        ],
        "in_abaad": [
            "بطاقة الأداء وأهداف الأداء المتفق عليها والتغذية الراجعة البيانية.",
            "أداة تشخيص أسباب الأداء تقترح حلولاً حسب نتيجة التشخيص.",
            "الشكر والتقدير بين الفريق، ولوحة «نظام الأداء في المركز».",
        ],
        "standards": [],
        "refs": ["carr2013", "daniels2014", "diener2009", "alvero2001"],
    },
]

DISCLAIMER = ("هذا الدليل يلخّص الأساس العلمي للإجراءات التي تدعمها أبعاد، ولا يُعدّ دراسة على المنصة نفسها ولا ضماناً لنتائج "
              "علاجية. القرار السريري مسؤولية المختص المؤهل، حسب حالة كل طفل وأخلاقيات المهنة.")


def scholar_url(ref_text):
    """رابط بحث في Google Scholar بعنوان المرجع للتحقق منه."""
    title = ref_text.split(").", 1)[-1].strip()
    title = title.split(". ", 1)[0].replace("*", "")
    return "https://scholar.google.com/scholar?q=" + quote_plus(title)


def ref_html(key):
    """المرجع بخط مائل لعنوان الكتاب/المجلة (النجوم ← <i>)."""
    import html
    import re
    text = html.escape(REFS[key])
    return re.sub(r"\*(.+?)\*", r"<i>\1</i>", text)


def all_ref_keys():
    """المراجع المستخدمة فعلاً، مرتبة أبجدياً كما في APA."""
    used = {k for t in TOPICS for k in t["refs"]} | {t["key_ref"] for t in TOPICS}
    return sorted(used, key=lambda k: REFS[k].lower())
