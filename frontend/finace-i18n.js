/**
 * finace-i18n.js — Tamil and Hindi for the app's interface.
 *
 * Text is written in English in the pages; this file swaps whole text nodes
 * (and a few attributes) that exactly match a known phrase, also in content
 * that pages render later. Amounts, names and data are never touched because
 * they never match a phrase. The AI Advisor answers in the same language
 * (saved on the account, see /prefs).
 *
 *   finaceI18n.lang()          → 'en' | 'hi' | 'ta'
 *   finaceI18n.set('ta')       → saves (browser + account) and reloads
 *   finaceI18n.t('Home')       → translated phrase, or the input
 */
(function () {
  'use strict';
  var KEY = 'finace_lang';
  var T = {
    hi: {
      'Menu': 'मेनू', 'Home': 'होम', 'Dashboard': 'डैशबोर्ड', 'Transactions': 'लेन-देन', 'Investments': 'निवेश',
      'Suggestions': 'सुझाव', 'Net Worth': 'कुल संपत्ति', 'Challenges': 'चुनौतियाँ', 'Household': 'परिवार',
      'Tools': 'टूल्स', 'Team': 'टीम', 'Notifications': 'सूचनाएँ', 'AI Chatbot': 'AI सलाहकार', 'Logout': 'लॉग आउट', '→ Logout': '→ लॉग आउट',
      'Guest': 'अतिथि', 'Not logged in': 'लॉग इन नहीं', 'Smart Finance Assistant': 'स्मार्ट वित्त सहायक',
      'All values in': 'सभी राशि', 'Ask AI Advisor': 'AI सलाहकार से पूछें', 'Good morning': 'सुप्रभात',
      'Good afternoon': 'नमस्ते', 'Good evening': 'शुभ संध्या', 'This month so far': 'इस महीने अब तक',
      'in': 'आय', 'out': 'खर्च', 'of budget used': 'बजट इस्तेमाल हुआ', 'Open dashboard': 'डैशबोर्ड खोलें',
      'Add a statement': 'स्टेटमेंट जोड़ें', "This week's challenge": 'इस हफ़्ते की चुनौती', 'day streak': 'दिन की लगातार बचत',
      ' day streak': ' दिन की लगातार बचत', 'Accept challenge': 'चुनौती स्वीकारें', 'More': 'और', 'All challenges': 'सभी चुनौतियाँ',
      'Statement net': 'स्टेटमेंट शुद्ध', 'Savings rate': 'बचत दर', 'Net worth': 'कुल संपत्ति', 'Open alerts': 'खुले अलर्ट',
      'Quick access': 'त्वरित पहुँच', 'Finance hub': 'वित्त केंद्र', 'Budget Tracking': 'बजट ट्रैकिंग', 'Savings Goals': 'बचत लक्ष्य',
      'Spending by Category': 'श्रेणी अनुसार खर्च', 'Recent Transactions': 'हाल के लेन-देन', 'Spending over time': 'समय के साथ खर्च',
      'Bills & subscriptions': 'बिल और सब्सक्रिप्शन', 'Edit': 'बदलें', 'Save': 'सहेजें', 'Cancel': 'रद्द करें', 'Close': 'बंद करें',
      'Download CSV': 'CSV डाउनलोड', '⬇ Download CSV': '⬇ CSV डाउनलोड', 'All transactions': 'सभी लेन-देन', 'Your transactions': 'आपके लेन-देन',
      'All': 'सभी', 'Credits': 'आय', 'Debits': 'खर्च', 'Net': 'शुद्ध', 'Shown': 'दिखाए गए', 'All months': 'सभी महीने',
      'All categories': 'सभी श्रेणियाँ', 'Date': 'तारीख', 'Details': 'विवरण', 'Type': 'प्रकार', 'Amount': 'राशि',
      'Credit': 'जमा', 'Debit': 'नामे', 'Add': 'जोड़ें', 'Paste bank SMS': 'बैंक SMS चिपकाएँ', 'Scan receipt': 'रसीद स्कैन करें',
      'Add cash expense': 'नकद खर्च जोड़ें', 'Auto-import': 'ऑटो-इम्पोर्ट', 'Finace Score': 'फ़ाइनेस स्कोर', 'Fix first': 'पहले यह सुधारें',
      'Tax helper': 'टैक्स सहायक', 'Credit cards': 'क्रेडिट कार्ड', 'Split a bill': 'बिल बाँटें', 'Old regime': 'पुरानी व्यवस्था',
      'New regime': 'नई व्यवस्था', 'Profile': 'प्रोफ़ाइल', 'My Profile': 'मेरी प्रोफ़ाइल', 'Sign Out': 'साइन आउट',
      'Phone notifications': 'फ़ोन सूचनाएँ', 'Turn on': 'चालू करें', 'Turn off': 'बंद करें', 'Language': 'भाषा',
      'Signed-in devices': 'साइन-इन डिवाइस', 'Your data': 'आपका डेटा', 'Get started': 'शुरू करें', 'Try sample data': 'नमूना डेटा आज़माएँ',
      'Remove sample data': 'नमूना डेटा हटाएँ', 'Invite': 'आमंत्रित करें', 'Share invite': 'आमंत्रण भेजें', 'Picked for you': 'आपके लिए चुनी गई',
      'Your challenges': 'आपकी चुनौतियाँ', 'History': 'इतिहास', 'Members': 'सदस्य', 'Shared budgets': 'साझा बजट',
      'Excellent': 'उत्कृष्ट', 'Good': 'अच्छा', 'Fair': 'ठीक', 'Needs work': 'सुधार चाहिए',
      'My money': 'मेरा पैसा', 'Grow': 'बढ़ाएँ', 'Plan': 'योजना', 'AI Advisor': 'AI सलाहकार', 'View profile': 'प्रोफ़ाइल देखें',
      'Log out': 'लॉग आउट', 'Ask AI': 'AI से पूछें', 'Spent this month': 'इस महीने का खर्च', 'Due next': 'अगला भुगतान', 'None': 'कोई नहीं',
      'left this month': 'इस महीने बचा', 'No money data yet this month': 'इस महीने का डेटा अभी नहीं है', 'No budget set': 'बजट तय नहीं',
      'Nothing added yet': 'अभी कुछ नहीं जोड़ा', 'No bills found yet': 'अभी कोई बिल नहीं मिला', 'No streak yet': 'अभी कोई सिलसिला नहीं',
      'Add a statement to start one': 'शुरू करने के लिए स्टेटमेंट जोड़ें', 'Add mine': 'अपना जोड़ें', 'Accept': 'स्वीकारें', 'Open': 'खोलें',
      'Emergency fund': 'आपातकालीन फंड', 'Debt load': 'कर्ज का बोझ', 'Insurance': 'बीमा', 'Consistency': 'नियमितता'
    },
    ta: {
      'Menu': 'மெனு', 'Home': 'முகப்பு', 'Dashboard': 'டாஷ்போர்டு', 'Transactions': 'பரிவர்த்தனைகள்', 'Investments': 'முதலீடுகள்',
      'Suggestions': 'பரிந்துரைகள்', 'Net Worth': 'நிகர மதிப்பு', 'Challenges': 'சவால்கள்', 'Household': 'குடும்பம்',
      'Tools': 'கருவிகள்', 'Team': 'குழு', 'Notifications': 'அறிவிப்புகள்', 'AI Chatbot': 'AI ஆலோசகர்', 'Logout': 'வெளியேறு', '→ Logout': '→ வெளியேறு',
      'Guest': 'விருந்தினர்', 'Not logged in': 'உள்நுழையவில்லை', 'Smart Finance Assistant': 'ஸ்மார்ட் நிதி உதவியாளர்',
      'All values in': 'அனைத்து தொகைகளும்', 'Ask AI Advisor': 'AI ஆலோசகரிடம் கேளுங்கள்', 'Good morning': 'காலை வணக்கம்',
      'Good afternoon': 'மதிய வணக்கம்', 'Good evening': 'மாலை வணக்கம்', 'This month so far': 'இந்த மாதம் இதுவரை',
      'in': 'வரவு', 'out': 'செலவு', 'of budget used': 'பட்ஜெட் பயன்பாடு', 'Open dashboard': 'டாஷ்போர்டு திற',
      'Add a statement': 'அறிக்கையைச் சேர்', "This week's challenge": 'இந்த வார சவால்', 'day streak': 'நாள் தொடர்',
      ' day streak': ' நாள் தொடர்', 'Accept challenge': 'சவாலை ஏற்கவும்', 'More': 'மேலும்', 'All challenges': 'அனைத்து சவால்கள்',
      'Statement net': 'அறிக்கை நிகரம்', 'Savings rate': 'சேமிப்பு விகிதம்', 'Net worth': 'நிகர மதிப்பு', 'Open alerts': 'திறந்த எச்சரிக்கைகள்',
      'Quick access': 'விரைவு அணுகல்', 'Finance hub': 'நிதி மையம்', 'Budget Tracking': 'பட்ஜெட் கண்காணிப்பு', 'Savings Goals': 'சேமிப்பு இலக்குகள்',
      'Spending by Category': 'வகை வாரியான செலவு', 'Recent Transactions': 'சமீபத்திய பரிவர்த்தனைகள்', 'Spending over time': 'காலப்போக்கில் செலவு',
      'Bills & subscriptions': 'பில்கள் & சந்தாக்கள்', 'Edit': 'திருத்து', 'Save': 'சேமி', 'Cancel': 'ரத்து', 'Close': 'மூடு',
      'Download CSV': 'CSV பதிவிறக்கு', '⬇ Download CSV': '⬇ CSV பதிவிறக்கு', 'All transactions': 'அனைத்து பரிவர்த்தனைகள்', 'Your transactions': 'உங்கள் பரிவர்த்தனைகள்',
      'All': 'அனைத்தும்', 'Credits': 'வரவுகள்', 'Debits': 'செலவுகள்', 'Net': 'நிகரம்', 'Shown': 'காட்டப்பட்டவை', 'All months': 'அனைத்து மாதங்கள்',
      'All categories': 'அனைத்து வகைகள்', 'Date': 'தேதி', 'Details': 'விவரம்', 'Type': 'வகை', 'Amount': 'தொகை',
      'Credit': 'வரவு', 'Debit': 'பற்று', 'Add': 'சேர்', 'Paste bank SMS': 'வங்கி SMS ஒட்டு', 'Scan receipt': 'ரசீதை ஸ்கேன் செய்',
      'Add cash expense': 'பணச் செலவைச் சேர்', 'Auto-import': 'தானியங்கி இறக்குமதி', 'Finace Score': 'ஃபைனேஸ் மதிப்பெண்', 'Fix first': 'முதலில் இதைச் சரிசெய்',
      'Tax helper': 'வரி உதவியாளர்', 'Credit cards': 'கிரெடிட் கார்டுகள்', 'Split a bill': 'பில்லைப் பகிர்', 'Old regime': 'பழைய முறை',
      'New regime': 'புதிய முறை', 'Profile': 'சுயவிவரம்', 'My Profile': 'என் சுயவிவரம்', 'Sign Out': 'வெளியேறு',
      'Phone notifications': 'தொலைபேசி அறிவிப்புகள்', 'Turn on': 'இயக்கு', 'Turn off': 'அணை', 'Language': 'மொழி',
      'Signed-in devices': 'உள்நுழைந்த சாதனங்கள்', 'Your data': 'உங்கள் தரவு', 'Get started': 'தொடங்குங்கள்', 'Try sample data': 'மாதிரி தரவை முயற்சி',
      'Remove sample data': 'மாதிரி தரவை நீக்கு', 'Invite': 'அழை', 'Share invite': 'அழைப்பைப் பகிர்', 'Picked for you': 'உங்களுக்காகத் தேர்ந்தவை',
      'Your challenges': 'உங்கள் சவால்கள்', 'History': 'வரலாறு', 'Members': 'உறுப்பினர்கள்', 'Shared budgets': 'பகிர்ந்த பட்ஜெட்கள்',
      'Excellent': 'மிகச் சிறந்தது', 'Good': 'நல்லது', 'Fair': 'சராசரி', 'Needs work': 'மேம்பாடு தேவை',
      'My money': 'என் பணம்', 'Grow': 'வளர்ச்சி', 'Plan': 'திட்டம்', 'AI Advisor': 'AI ஆலோசகர்', 'View profile': 'சுயவிவரம் காண்க',
      'Log out': 'வெளியேறு', 'Ask AI': 'AI-யிடம் கேள்', 'Spent this month': 'இந்த மாத செலவு', 'Due next': 'அடுத்த கட்டணம்', 'None': 'இல்லை',
      'left this month': 'இந்த மாதம் மீதம்', 'No money data yet this month': 'இந்த மாத தரவு இன்னும் இல்லை', 'No budget set': 'பட்ஜெட் இல்லை',
      'Nothing added yet': 'இன்னும் எதுவும் சேர்க்கவில்லை', 'No bills found yet': 'பில்கள் இன்னும் இல்லை', 'No streak yet': 'தொடர் இன்னும் இல்லை',
      'Add a statement to start one': 'தொடங்க அறிக்கையைச் சேர்', 'Add mine': 'என்னுடையதைச் சேர்', 'Accept': 'ஏற்கவும்', 'Open': 'திற',
      'Emergency fund': 'அவசர நிதி', 'Debt load': 'கடன் சுமை', 'Insurance': 'காப்பீடு', 'Consistency': 'சீரான செலவு'
    }
  };

  function lang() {
    var l = 'en';
    try { l = localStorage.getItem(KEY) || 'en'; } catch (_) {}
    return T[l] ? l : 'en';
  }
  var current = lang();
  var dict = T[current] || null;

  // Icons and arrows around a phrase stay ("💾 Save goals →"), and numbers are
  // matched as '#', so "In 3 days" finds "In # days".
  var EDGES = /^([^\p{L}\p{N}₹#]*)([\s\S]*?)([^\p{L}\p{N})%?!.…]*)$/u;
  var NUMBERS = /\d[\d,]*(?:\.\d+)?/g;

  function phrase(text) {
    if (!/[A-Za-z]{2}/.test(text)) return null;
    if (dict[text]) return dict[text];
    var numbers = text.match(NUMBERS);
    if (!numbers) return null;
    var found = dict[text.replace(NUMBERS, '#')];
    if (!found) return null;
    var i = 0; // '#' takes the numbers in order; {2} is the second one where the order differs
    return found.replace(/#(?!#)|\{(\d)\}/g, function (_, n) { return numbers[n ? n - 1 : i++]; });
  }

  function t(text) {
    if (!dict) return text;
    var clean = String(text).trim().replace(/\s+/g, ' ');
    if (!clean) return text;
    var found = phrase(clean);
    if (!found && clean.indexOf(' · ') > 0) { // "14 Dec · Shopping": each part by itself
      var joined = clean.split(' · ').map(function (part) { return phrase(part) || part; }).join(' · ');
      if (joined !== clean) found = joined;
    }
    if (!found) {
      var parts = EDGES.exec(clean);
      var inner = parts && (parts[1] || parts[3]) ? phrase(parts[2]) : null;
      if (!inner) return text;
      found = parts[1] + inner + parts[3];
    }
    return String(text).replace(/^(\s*)[\s\S]*?(\s*)$/, function (_, before, after) { return before + found + after; });
  }

  function translate(root) {
    if (!dict || !root) return;
    var walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
      acceptNode: function (n) {
        var p = n.parentNode;
        if (!p || /^(SCRIPT|STYLE|TEXTAREA|CODE|PRE)$/.test(p.nodeName) || p.closest('[data-no-i18n], .md, .msg')) return NodeFilter.FILTER_REJECT;
        return t(n.nodeValue) !== n.nodeValue ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_SKIP;
      }
    });
    var nodes = [];
    while (walker.nextNode()) nodes.push(walker.currentNode);
    nodes.forEach(function (n) {
      var p = n.parentNode;
      // A choice without its own value sends its text: keep sending the English one.
      if (p.nodeName === 'OPTION' && !p.hasAttribute('value')) p.setAttribute('value', p.textContent.trim());
      n.nodeValue = t(n.nodeValue);
    });
    (root.querySelectorAll ? root.querySelectorAll('[placeholder],[aria-label],[title]') : []).forEach(function (el) {
      ['placeholder', 'aria-label', 'title'].forEach(function (a) {
        var v = el.getAttribute(a);
        var translated = v && t(v);
        if (v && translated !== v) el.setAttribute(a, translated);
      });
    });
  }

  function set(code) {
    if (!T[code] && code !== 'en') return Promise.resolve();
    try { localStorage.setItem(KEY, code); } catch (_) {}
    var save = window.FINACE_API_BASE && window.finaceAuth && window.finaceAuth.getUser()
      ? fetch(window.FINACE_API_BASE + '/prefs', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ language: code }) }).catch(function () {})
      : Promise.resolve();
    // Where the browser can't store the choice, reloading would change nothing (and could loop).
    return save.then(function () { if (lang() === code) location.reload(); });
  }

  if (dict) {
    document.documentElement.lang = current;
    var pending = false;
    var run = function () { pending = false; translate(document.body); };
    var start = function () {
      run();
      new MutationObserver(function () { if (!pending) { pending = true; requestAnimationFrame(run); } })
        .observe(document.body, { childList: true, subtree: true, characterData: false });
    };
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
  }

  function add(phrases) {
    if (!dict) return;
    Object.keys(phrases).forEach(function (key) { if (!dict[key]) dict[key] = phrases[key]; });
    if (document.body) translate(document.body);
  }

  window.finaceI18n = { lang: function () { return current; }, set: set, t: t, add: add, languages: { en: 'English', hi: 'हिन्दी', ta: 'தமிழ்' } };

  if (dict) {
    var more = document.createElement('script');
    more.src = 'lang-' + current + '.js';
    document.head.appendChild(more);
  }
})();
