(function () {
  'use strict';

  const LIVE = Boolean(window.WRAPPED_LIVE);
  let D = window.WRAPPED || (LIVE ? null : {});
  let status = null;
  let offline = false;
  const nf = new Intl.NumberFormat('ru-RU');
  const fmt = (n) => nf.format(Math.round(n || 0));
  const MONTHS = ['янв', 'фев', 'мар', 'апр', 'май', 'июн', 'июл', 'авг', 'сен', 'окт', 'ноя', 'дек'];
  const MONTHS_FULL = ['январь', 'февраль', 'март', 'апрель', 'май', 'июнь', 'июль', 'август', 'сентябрь', 'октябрь', 'ноябрь', 'декабрь'];
  const MONTHS_GEN = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря'];
  const MONTHS_IN = ['январе', 'феврале', 'марте', 'апреле', 'мае', 'июне', 'июле', 'августе', 'сентябре', 'октябре', 'ноябре', 'декабре'];
  const LIGHTS = ['#ff5a6e', '#f6c453', '#5be0a3', '#8fd3ff', '#c792ff'];

  function plural(n, one, few, many) {
    const a = Math.abs(n) % 100;
    const b = a % 10;
    if (a > 10 && a < 20) return many;
    if (b > 1 && b < 5) return few;
    if (b === 1) return one;
    return many;
  }

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }

  const compact = new Intl.NumberFormat('ru-RU', { notation: 'compact', maximumFractionDigits: 1 });
  const num = n => !Number.isFinite(n) ? '—' : n >= 1e6 ? compact.format(n) : nf.format(n);
  const usd = n => (n > 0 && n < 100 ? (Math.round(n * 100) / 100).toLocaleString('ru-RU') : num(Math.round(n))) + ' $';
  const date = s => /^\d{4}-\d\d-\d\d$/.test(s) ? Number(s.slice(8)) + ' ' + MONTHS_GEN[Number(s.slice(5, 7)) - 1] : '';
  const totals = () => D.totals || {};
  const agents = () => Object.values(D.agents || {}).filter(a => a.present);
  const sources = () => D.coverage?.sources || [];
  const badges = () => (D.badges || []).slice(0, 15);
  const stats = () => {
    const t = totals();
    return [['Сессии', t.sessions], ['Дни вместе', t.activeDays], ['Твои ходы', t.turns], ['Файлы', t.files], ['Токены', t.tokens?.total], ['Субагенты', D.auto?.subagents]];
  };
  const gh = () => D?.github || {};
  function postcardStats() {
    const g = gh(), t = totals();
    const pairs = [['Коммиты',g.commits],['Принято PR',g.merged],['Чужие PR с ревью',g.reviewed],
      ['Дни на GitHub',g.days && Object.keys(g.days).length],['Сессии с агентами',t.sessions || null],
      ['Токены',t.tokens?.total || null],['Звёзды проектам',g.stars],['Открыто задач',g.issues]];
    return pairs.filter(([,v])=>v != null).slice(0,6).map(([k,v])=>[k,num(v)]);
  }
  const tiles = pairs => '<div class="metrics">' + pairs.filter(([,v]) => v != null).map(([k,v]) =>
    '<div><strong>' + esc(typeof v === 'number' ? num(v) : v) + '</strong><small>' + esc(k) + '</small></div>').join('') + '</div>';
  const hero = value => '<div class="headline">' + esc(value) + '</div>';
  const note = value => '<p class="subtitle">' + esc(value) + '</p>';
  const panel = (k,title,body) => '<div class="kicker">' + esc(k) + '</div><h1 class="title">' + esc(title) + '</h1><section class="scene">' + body + '</section>';
  const stories = [];
  const PACE = Number(new URLSearchParams(location.search).get('pace')) || 1.5;
  const add = (id, seconds, available, render) => stories.push({id, duration: seconds * PACE * 1000, available, render});
  const early = () => LIVE && !finished();
  const dayEntries = () => Object.entries(D.days || {}).filter(([d]) => d.startsWith(D.year + '-') && date(d));
  function peakDay(key) {
    const top = D.days?.topDay;
    if (top?.[key] > 0 && date(top.date)) return [top.date,top];
    return dayEntries().filter(([,v]) => v?.[key] > 0).sort((a,b) => b[1][key] - a[1][key])[0];
  }
  function chart(values, labels, description, missing) {
    const max = Math.max(1,...values);
    return '<div class="plot" role="img" aria-label="' + esc(description + '. ' + values.map((v,i) => labels[i] + ': ' + (missing && !v ? 'нет данных' : num(v))).join(', ')) + '">' +
      values.map((v,i) => '<div class="column"><i class="' + (missing && !v ? 'absent' : '') + '" style="height:' + (v/max*100) + '%"></i><small>' + (values.length === 12 || i % 4 === 0 ? labels[i] : '') + '</small></div>').join('') + '</div>';
  }
  const countDays = () => Object.keys(gh().days || {}).length;
  function duration(seconds) {
    if (seconds < 60) return Math.round(seconds)+' с';
    if (seconds < 3600) return Math.round(seconds/60)+' мин';
    if (seconds < 86400) return (seconds/3600).toFixed(1)+' ч';
    return Math.floor(seconds/86400)+' дн.';
  }
  const rank = rows => rows.map(([name,value]) => '<div class="ranking"><strong>'+esc(name)+'</strong> · '+num(value)+'</div>').join('');
  add('intro', 6, () => true, () => panel('GitHub · '+D.year, (D.name || 'Привет')+', вот твой год',
    hero(D.year)+note(gh().joined ? 'На GitHub с '+gh().joined.slice(0,4)+' года' : '')+
    note(D.partial ? 'Часть источников недоступна' : '')));
  add('overview', 8, () => gh().commits != null, () => panel('Вклад в проекты','Что успел за год',
    tiles([['Коммиты',gh().commits],['Репозитории с коммитами',gh().repos],['Открыто PR',gh().opened],['Ревью',gh().reviews]])+
    note((gh().files == null ? 'По данным профиля GitHub' : 'По всем доступным веткам.' + (gh().profileCommits != null ? ' В профиле GitHub — '+num(gh().profileCommits)+'.' : '')) + (gh().restricted ? ' Часть активности скрыта.' : ''))));
  add('calendar', 9, () => countDays(), () => {
    const days = gh().days;
    const rows = MONTHS.map((m,i) => '<div><small>'+m+'</small>'+Array.from({length:new Date(Date.UTC(D.year,i+1,0)).getUTCDate()},(_,j)=>{
      const day = [D.year,String(i+1).padStart(2,'0'),String(j+1).padStart(2,'0')].join('-');
      return '<i title="'+day+' · '+(days[day]||0)+'" class="'+(days[day]?'lit':'')+'"></i>';
    }).join('')+'</div>');
    return panel('Календарь GitHub', countDays()+' '+plural(countDays(),'день','дня','дней')+' с вкладом в проекты',
      '<div class="lights">'+rows.join('')+'</div>'+note('Самая длинная серия — '+gh().streak+' дн.'));
  });
  add('months', 8, () => countDays(), () => {
    const v = MONTHS.map((_,i)=>Object.entries(gh().days).reduce((sum,[day,n])=>sum+(Number(day.slice(5,7))===i+1?n:0),0));
    return panel('По месяцам','Больше всего событий в '+MONTHS_IN[v.indexOf(Math.max(...v))],chart(v,MONTHS,'Вклад в проекты по месяцам',false)+note('За месяц — '+num(Math.max(...v))));
  });
  add('', 8, () => gh().projects?.length, () => panel('Репозитории','Куда ты возвращался',rank(gh().projects)+note('Дни с коммитами, открытием PR или задачи, своим слиянием или ревью')));
  add('stars', 8, () => gh().stars || gh().received, () => panel('Звёзды',gh().starDays != null ? 'Сначала звезда. Через '+gh().starDays+' дн. — твой PR' : 'Какие проекты заметили',
    tiles([['Поставил',gh().stars],['Получили твои проекты',gh().received]]) + note('Звёзды за год, которые остались на месте. Полученные — без форков.')));
  add('pulls', 8, () => gh().opened || gh().merged || gh().discarded, () => panel('Pull requests','Принято твоих PR за год',
    hero(num(gh().merged))+tiles([['Открыл',gh().opened],['Из них открыты сейчас',gh().openNow],['Закрыты без слияния',gh().discarded],['Влил сам',gh().selfMerged],['Влил сам без ревью людей',gh().solo]])));
  add('changes', 8, () => gh().touches, () => panel('Изменения','А сколько ты удалил?',
    hero('−'+num(gh().removed))+tiles([['Добавлено строк',gh().added],['Коммитов',gh().commits],
      ['Разных файлов',gh().files],['Изменений файлов',gh().touches]])+
    note(gh().truncated ? 'GitHub вернул не все файлы. Часть изменений не вошла в счётчик.' : 'По всем твоим коммитам, включая прямые пуши и слияния. Один SHA считаем один раз.')));
  add('languages', 8, () => gh().languages?.length, () => panel('Языки','На чём ты писал',rank(gh().languages)+note('По расширениям разных файлов в твоих коммитах.' + (gh().truncated ? ' Часть файлов недоступна.' : ''))));
  add('', 8, () => gh().fast != null, () => panel('Скорость','Самый быстрый PR приняли за '+duration(gh().fast),
    tiles([['Медиана',duration(gh().median)],['Самый долгий',duration(gh().slow)],['До ревью, медиана',gh().firstReview == null ? null : duration(gh().firstReview)]])+
    note(gh().slow>=86400 ? 'Дольше всех ждал PR от '+gh().span[0]+'. Влили '+gh().span[1]+'.' : 'От открытия до слияния')));
  add('hours', 8, () => gh().hours?.some(Boolean), () => panel('На часах','Чаще всего — в '+gh().hours.indexOf(Math.max(...gh().hours))+':00',
    chart(gh().hours,gh().hours.map((_,i)=>String(i)),'Коммиты, открытие PR и задач, ревью, свои слияния',false)+
    (gh().night == null ? '' : note('PR после 18:00 по пятницам — '+gh().friday+' · ночью до 6:00 — '+gh().night+' · принято в выходные — '+gh().weekend))));
  add('incoming', 8, () => gh().incoming?.length, () => panel('Твои PR','Кто чаще всех смотрел твой код',rank(gh().incoming)+note('По числу разных PR с ревью за год')));
  add('outgoing', 8, () => gh().reviewed, () => panel('Твои ревью','А чей код чаще смотрел ты?',rank(gh().outgoing)+tiles([['Разных PR',gh().reviewed],['Одобрений',gh().approvals]])));
  add('mutual', 8, () => gh().mutual?.length, () => {
    const [person,received,given] = gh().mutual[0];
    return panel('Встречные ревью','Вы с '+person+' сработались',tiles([['Твоих PR посмотрели',received],['Ты посмотрел',given]]));
  });
  add('comments', 8, () => gh().longestThread > 1, () => panel('Обсуждения','В одной ветке под кодом',hero(num(gh().longestThread))+note('Всего комментариев к коду в принятых PR — '+num(gh().comments))));
  add('issues', 8, () => gh().issues || gh().closed || gh().linked, () => panel('GitHub Issues','Свои задачи ты тоже закрывал?',
    tiles([['Создал',gh().issues],['Закрыл сам',gh().closed],['Закрылись твоими PR',gh().linked]])+note('Закрытия собственных задач за год. Категории могут пересекаться.')));
  add('firstReview', 8, () => gh().decisions, () => panel('Первое решение','С первого раза',hero(gh().firstApproved+' из '+gh().decisions)+note('Принятые PR, где первым решением человека было одобрение.')));
  add('', 8, () => gh().ai, () => panel('Соавторы','В этих PR отметился ИИ',hero(gh().ai+' из '+gh().merged)+note('По подписям в описаниях принятых PR и сообщениях коммитов.')));
  const timeline = () => sources().filter(s=>s.present);
  add('timeline', 8, () => timeline().some(s => s.present), () => panel('Хроника','Когда вы встретились', '<ol class="timeline">' + timeline().map(s =>
    '<li><strong>' + esc(s.label) + '</strong><small>' + esc(s.present ? [date(s.first),date(s.last)].filter(Boolean).join(' — ') || 'Дата неизвестна' : 'Нет данных') + '</small></li>').join('') + '</ol>'));
  const mergedScale = () => totals().sessions < 3 && totals().tokens?.total > 0;
  add('', 7.5, () => totals().sessions && !mergedScale(), () => panel('Масштаб','Сколько раз ты звал агента',hero(num(totals().sessions)) + note(plural(totals().sessions,'сессия','сессии','сессий')) + tiles(stats().slice(1,4))));
  add('', 8, () => totals().tokens?.total > 0, () => {
    const t = totals().tokens;
    return panel('Токен-буран','Через контекст пролетело',hero(num(t.total)) + note('токенов') + tiles([['Вход',t.input],['Выход',t.output],['Чтение кэша',t.cacheRead ?? t.cache_read],['Запись кэша',t.cacheWrite ?? t.cache_write]]) + (mergedScale() ? tiles(stats().slice(0,4)) : ''));
  });
  add('', 8, () => totals().cost?.estimated > 0 || totals().cost?.logged > 0 || peakDay('cost') || peakDay('tokens'), () => {
    const c = totals().cost || {};
    const expensive = peakDay('cost'), heavy = peakDay('tokens');
    return panel('Стоимость','Во что обошлись разговоры', (c.estimated != null ? hero('≈ ' + usd(c.estimated)) + note(c.priced != null && Math.abs(c.priced-c.estimated) > 1 ? 'Факт + оценка по прайсу' : 'Оценка по прайсу моделей') : '') +
      (c.logged != null ? tiles([['По журналам',usd(c.logged)]]) : '') + (c.coverage != null && c.coverage < 0.95 ? note('Цены покрывают ' + Math.round(c.coverage*100) + '% токенов') : '') + (expensive ? note('Самый дорогой день — ' + date(expensive[0]) + ', ' + usd(expensive[1].cost)) : heavy ? note('Больше всего токенов — ' + date(heavy[0])) : note('В журналах нет стоимости по дням.')));
  });
  add('agentMonths', 8.5, () => D.months?.filter(m => m.sessions > 0).length >= 2, () => {
    const v = MONTHS.map((_,i) => D.months.find(m => m.month === i+1)?.sessions || 0);
    const i = v.indexOf(Math.max(...v));
    return panel('Год по месяцам','Твой год в 12 столбиках',chart(v,MONTHS,'Сессии по месяцам',true) + note('Больше всего сессий в ' + MONTHS_IN[i] + ' — ' + num(v[i])) + note('Пунктир — месяцы без данных.'));
  });
  add('agentDays', 9, () => dayEntries().some(([,v]) => typeof v === 'number' ? v > 0 : v?.turns || v?.tools || v?.sessions || v?.tokens), () => {
    const rows = MONTHS.map((m,i) => {
      const length = new Date(Date.UTC(D.year,i+1,0)).getUTCDate();
      return '<div><small>' + m + '</small>' + Array.from({length},(_,j) => {
        const d = D.days[[D.year,String(i+1).padStart(2,'0'),String(j+1).padStart(2,'0')].join('-')];
        return '<i class="' + ((typeof d === 'number' ? d : d?.turns || d?.tools || d?.sessions || d?.tokens) > 0 ? 'lit' : '') + '"></i>';
      }).join('') + '</div>';
    }).join('');
    return panel('Гирлянда года','Каждый огонёк — день вместе','<div class="lights" role="img" aria-label="Дни активности по месяцам">' + rows + '</div>' + tiles([['Дни вместе',totals().activeDays],['Дней подряд',totals().streak]]));
  });
  add('agentHours', 8.5, () => D.hours?.some(v => v > 0), () => {
    const v = Array.from({length:24},(_,i) => D.hours[i] || 0);
    const h = v.indexOf(Math.max(...v));
    return panel('Твой почерк',h < 5 || h >= 22 ? 'Сегодня ты сова' : h < 10 ? 'Привет, жаворонок!' : 'Днём ты в своей стихии',chart(v,v.map((_,i) => String(i)),'События по часам',false) + note('Пик активности — ' + h + ':00') + tiles([['Субагенты',D.auto?.subagents]]));
  });
  add('agentTools', 8, () => D.tools?.some(t => t.count > 0), () => panel('Инструменты','Что было под рукой','<div class="tool-grid">' + tiles(D.tools.filter(t => t.count > 0).slice(0,8).map(t => [t.name,t.count])) + '</div>' + tiles([['Ошибки инструментов',D.toolErrors ?? totals().toolErrors]])));
  let modelOrder = 'tokens';
  add('', 9, () => D.models?.some(m => m.tokens > 0 || m.cost > 0), () => {
    const hasTokens = D.models.some(m => m.tokens > 0);
    const hasCost = D.models.some(m => m.cost > 0);
    const key = hasTokens && (!hasCost || modelOrder === 'tokens') ? 'tokens' : 'cost';
    const switchOrder = hasTokens && hasCost ? '<button class="sort-models" data-action="model-order">' +
      (key === 'tokens' ? 'Показать по стоимости' : 'Показать по токенам') + '</button>' : '';
    const models = D.models.filter(m => m[key] > 0).sort((a,b) => b[key]-a[key]);
    const sum = models.reduce((n,m) => n+m[key],0);
    return panel('Модели','Кто думал с тобой',models.slice(0,5).map(m => {
      const pct = 100*m[key]/sum;
      return '<div class="ranking"><strong>' + esc(m.id) + '</strong><small>' + num(key === 'tokens' ? m.tokens : m.cost) + (key === 'tokens' ? ' ток.' : ' $') + (key === 'tokens' && m.cost != null ? ' · ' + usd(m.cost) : '') + ' · ' + num(Math.round(pct*10)/10) + '%</small><i style="width:' + pct + '%"></i></div>';
    }).join('') + switchOrder);
  });
  add('', 9, () => agents().length, () => {
    const cast = agents().sort((a,b) => (b.turns || 0)-(a.turns || 0));
    const sum = cast.reduce((n,a) => n+(a.turns || 0),0);
    return panel('Каст года',cast.length === 1 ? 'Твой соло-герой' : 'Кто был рядом',tiles(cast.map(a => [a.turns == null || !sum ? 'Доля ходов неизвестна' : num(Math.round(1000*a.turns/sum)/10) + '% ходов',a.emoji + ' ' + a.label])));
  });
  add('', 8, () => D.longestBreak >= 7 || D.phrases?.length, () => panel('Из переписки',
    D.longestBreak >= 7 ? 'Через '+D.longestBreak+' дн. ты вернулся в тот же чат' : 'Коротко и по делу',
    rank(D.phrases || []) + note('Считаем целые сообщения из короткого словаря.')));
  add('', 9, () => D.timing?.total, () => {
    const t = D.timing;
    const start = Math.min(...t.lanes.map(v=>v[0])), end = Math.max(...t.lanes.map(v=>v[1]));
    const lines = t.lanes.map(([a,b])=>'<i style="margin-left:'+100*(a-start)/(end-start)+'%;width:'+100*(b-a)/(end-start)+'%"></i>').join('');
    return panel('Основные чаты Codex', t.when+' · одновременно открытых ходов — '+t.peak,
      '<div class="lanes">'+lines+'</div>'+tiles([['Суммарно',duration(t.total)],['Хотя бы один',duration(t.elapsed)],['Два и больше',duration(t.overlap)]])+note('Включая ожидание внутри хода. Показано до восьми запусков.'));
  });
  add('', 8, () => D.extras?.length, () => panel('MCP и скиллы','Что вызывали агенты',rank(D.extras)+note('Чтение инструкции считается отдельно от запуска скилла.')));
  add('', 8, () => gh().sharedDays, () => panel('В один день','И GitHub, и агенты',hero(num(gh().sharedDays))+note('Дни с запросами агентам и событиями GitHub.')+note('Общих репозиториев за год — '+gh().matchingProjects)));
  add('', 8, () => ['sessions','subagents','calls'].some(k => D.auto?.[k] > 0), () => panel('Агенты без тебя','Пока ты занимался своим',note('Автоматизации и субагенты — без твоего участия.') + tiles([['Автосессии',D.auto.sessions],['Субагенты',D.auto.subagents],['Вызовы модели',D.auto.calls]].filter(([,v]) => v != null && v !== 0))));
  add('', 12, () => badges().length, () => panel('Значки года',badges().reduce((n,b) => n+b.level,0) + ' звёзд из ' + badges().length*3,'<div class="badges">' + badges().map((b,i) =>
    '<button class="badge ' + (b.level ? '' : 'locked') + '" data-badge="' + i + '"><span class="b-emoji">' + esc(b.emoji) + '</span><span class="b-title">' + esc(b.title) + '</span><span class="b-stars">' + '★'.repeat(b.level) + '☆'.repeat(3-b.level) + '</span></button>').join('') + '</div>'));
  add('', 10, () => D.persona?.title, () => {
    const p = D.persona, others = (D.personas || []).filter(a => a.id !== p.id).sort((a,b) => b.score-a.score).slice(0,3);
    return panel('Твой персонаж',p.title,hero(p.emoji) + note(p.about) + (others.length ? note('Ещё в тебе живут') + tiles(others.map(a => [a.title,a.emoji])) : ''));
  });
  let archiveBusy = false;
  let archiveStatus = '';
  add('', 15, () => true, () => panel('Мой ' + D.year + ' на GitHub',D.name || 'Твоя открытка',('<div class="metrics postcard-metrics">' + postcardStats().map(([k,v]) => '<div><strong>' + esc(v) + '</strong><small>' + esc(k) + '</small></div>').join('') + '</div>') + '<div class="stamp-strip">' + badges().map(b => '<span title="' + esc(b.title) + '">' + esc(b.emoji) + '</span>').join('') + `</div>
    <div class="postcard-actions">
      <button class="btn" data-action="open-sheet">Поделиться открыткой</button>
      <button class="btn secondary" data-action="download-stories" aria-disabled="${archiveBusy}">Скачать все слайды (ZIP)</button>
      <p class="archive-status" role="status" aria-atomic="true">${esc(archiveStatus)}</p>
      <button class="link-btn" data-action="restart">Посмотреть ещё раз</button>
    </div>`));
  // ---------- движок ----------
  let tip = null;
  let tipFor = null;
  let pausedBeforeTip = false;
  const phone = document.getElementById('phone');
  const storyEl = document.getElementById('story');
  const progressEl = document.getElementById('progress');

  progressEl.innerHTML = stories.map(() => '<div class="bar"><div class="fill"></div></div>').join('');
  const bars = Array.from(progressEl.querySelectorAll('.bar'));
  const fills = Array.from(progressEl.querySelectorAll('.fill'));
  const defaultBg = getComputedStyle(phone).backgroundImage;
  const PROGRESS_BG = 'radial-gradient(120% 80% at 50% 0%, #1d3270, #0b1530 60%, #070d20)';

  const params = new URLSearchParams(location.search);
  const hold = params.has('hold');
  let current = 0;
  let elapsed = 0;
  let last = 0;
  let paused = false;
  let mode = 'stories';
  let progressHtml = '';

  const finished = () => !LIVE || Boolean(status?.finished);
  let selectedData, visible;
  function selected() {
    if (selectedData === D) return visible;
    selectedData = D;
    if (gh().reviewed && mode !== 'stories') {
      const order = ['intro','overview','calendar','pulls','incoming','outgoing','mutual'];
      const priority = story => order.includes(story.id) ? order.indexOf(story.id) : order.length;
      stories.sort((a,b)=>priority(a)-priority(b));
    }
    const available = stories.map((story,i)=>story.available() ? i : -1).filter(i=>i >= 0);
    const chosen = new Set(available);
    const optional = gh().reviewed
      ? ['agentMonths','agentDays','agentHours','timeline','agentTools','hours','months','stars','languages','issues']
      : ['agentMonths','agentDays','agentHours','timeline','agentTools','hours','mutual','firstReview','comments','incoming'];
    for (const id of optional) {
      if (chosen.size <= 26) break;
      chosen.delete(stories.findIndex(story=>story.id===id));
    }
    visible = [...chosen];
    return visible;
  }
  function isReady(i) {
    if (!D || !stories[i]) return false;
    if (LIVE && !finished() && i >= stories.length-3) return false;
    if (finished()) return selected().includes(i);
    return Boolean(stories[i].available());
  }

  function nextReady(from, dir) {
    for (let i = from; i >= 0 && i < stories.length; i += dir) if (isReady(i)) return i;
    return -1;
  }

  const readyCount = () => stories.filter((_, i) => isReady(i)).length;

  // ---------- место в сторис переживает обновление страницы ----------
  const spotKey = () => (status ? `gh-wrapped:${status.login}:${status.year}` : D ? `gh-wrapped:${D.login}:${D.year}` : null);

  function saveSpot() {
    if ((LIVE && !status) || !spotKey()) return;
    try {
      localStorage.setItem(spotKey(), JSON.stringify({ mode, story: current }));
    } catch (error) { /* хранилище недоступно — просто не запоминаем */ }
  }

  function loadSpot() {
    try {
      return spotKey() ? JSON.parse(localStorage.getItem(spotKey()) || 'null') : null;
    } catch (error) {
      return null;
    }
  }

  function show(index) {
    const start = Math.max(0, Math.min(stories.length - 1, index));
    const forward = nextReady(start, 1);
    const target = forward >= 0 ? forward : nextReady(start, -1);
    if (target < 0) {
      showProgress();
      return;
    }
    mode = 'stories';
    phone.classList.remove('collecting');
    current = target;
    elapsed = 0;
    const story = stories[current];
    phone.style.background = story.bg || defaultBg;
    hideTip();
    storyEl.innerHTML = story.render();
    const position = stories.slice(0,current+1).filter((_,i)=>isReady(i)).length;
    document.getElementById('announcement').textContent = 'Экран ' + position + ' из ' + readyCount() + '. ' + storyEl.querySelector('h1').textContent;
    phone.classList.toggle('empty-year', !postcardStats().length);
    markBars();
    fills.forEach((f, i) => { f.style.width = i < current ? '100%' : '0%'; });

    if (current === stories.length - 1) cardBlob();
    saveSpot();
  }

  function go(dir) {
    if (mode === 'progress') {
      if (dir > 0 && readyCount()) watch();
      return;
    }
    const target = nextReady(current + dir, dir);
    if (target >= 0) show(target);
    else if (dir > 0 && !finished()) showProgress();
  }

  function watch() {
    show(isReady(current) && current < stories.length - 1 ? current : 0);
  }

  // ---------- экран сбора ----------
  function humanEta(seconds) {
    const minutes = Math.round(seconds / 60);
    if (minutes < 1) return 'меньше минуты';
    if (minutes < 60) return `${minutes} мин`;
    return `${Math.floor(minutes / 60)} ч ${minutes % 60} мин`;
  }

  function stageRow(st) {
    const markers = {pending:'○', running:'…', done:'✓', failed:'×', skipped:'—'};
    return `<li class="st"><span class="grow"><span class="st-title">${esc(st.label || st.title)}</span><span class="st-note">${esc(st.note)}</span></span><span class="num">${markers[st.state] || '○'}</span></li>`;

  }

  function renderProgress() {
    if (!status) {
      return `
      <div class="spacer"></div>
      <div class="center" style="display:flex;flex-direction:column">
        <div class="emoji-hero bounce">🎄</div>
        <div class="subtitle" style="margin-top:12px">${offline ? 'Сборщик не отвечает. Запусти его снова — продолжит с того же места.' : 'Подключаюсь к сборщику…'}</div>
      </div>
      <div class="spacer"></div>`;
    }
    const s = status;
    const ready = readyCount();
    const pct = Math.floor(s.percent * 100);
    let eta = 'считаю, сколько осталось…';
    if (s.finished) eta = 'всё собрано';
    else if (s.etaSeconds != null) eta = `осталось ≈ ${humanEta(s.etaSeconds)}${s.measured ? '' : ' (прикидка)'}`;
    const bulbs = stories.map((_, i) => `<span class="bulb ${isReady(i) ? 'on' : ''}" style="--c:${LIGHTS[i % LIGHTS.length]}"></span>`).join('');
    let warn = '';
    if (offline) {
      warn = `<div class="card warn"><div class="label">Сборщик остановлен</div><div class="note">Запусти его снова — продолжит с того же места:</div><code>${esc(s.command || "python3 wrapped.py")}</code></div>`;
    } else if (s.error) {
      warn = `<div class="card warn"><div class="note">${esc(s.error)}</div></div>`;
    }
    let button = 'Скоро можно будет смотреть';
    if (s.finished) button = 'Смотреть итоги';
    else if (ready) button = `Смотреть, что готово (${ready})`;
    return `
      <div class="kicker">Итоги ${s.year}</div>
      <div class="title">${s.finished ? 'Итоги готовы' : 'Собираю твой год'}</div>
      <div class="collect-head"><div class="big gold">${pct}<small>%</small></div><div class="subtitle">${eta}</div></div>
      <div class="bulbs" title="Экраны сторис: горят готовые">${bulbs}</div>
      <div class="bulbs-note">Готово экранов: ${ready} из ${stories.length}</div>
      <ul class="stages">${Object.values(s.stages || {}).map(stageRow).join('')}</ul>
      ${warn}
      <div class="spacer"></div>
      <button class="btn" data-action="watch" ${ready ? '' : 'disabled'}>${button}</button>
      <div class="footnote">Вкладку можно обновить или закрыть — сбор идёт в терминале. Остановишь скрипт — запусти снова, скачанное не пропадёт.</div>`;
  }

  function showProgress() {
    const entering = mode !== 'progress';
    mode = 'progress';
    phone.classList.add('collecting');
    phone.style.background = PROGRESS_BG;
    progressHtml = renderProgress();
    storyEl.innerHTML = progressHtml;
    if (entering) {
      storyEl.querySelectorAll(':scope > *').forEach((el, i) => {
        el.classList.add('reveal');
        el.style.animationDelay = `${i * 0.05}s`;
      });
    }
    saveSpot();
  }

  function refreshProgress() {
    if (mode !== 'progress') return;
    const html = renderProgress();
    if (html === progressHtml) return;
    progressHtml = html;
    storyEl.innerHTML = html;
  }

  // ---------- опрос сборщика ----------
  const pill = LIVE ? document.createElement('button') : null;
  if (pill) {
    pill.className = 'collect-pill';
    pill.dataset.action = 'progress';
    phone.appendChild(pill);
  }

  async function pollOnce() {
    try {
      const response = await fetch('/api/status', { cache: 'no-store' });
      const next = await response.json();
      const changed = !status || next.dataVersion !== status.dataVersion;
      offline = false;
      if (changed && next.dataVersion > 0) {
        await new Promise((resolve,reject) => {
          const script = document.createElement('script');
          script.onload = () => { script.remove(); resolve(); };
          script.onerror = () => { script.remove(); reject(new Error('data.js')); };
          script.src = 'data.js?v=' + encodeURIComponent(next.dataVersion);
          document.head.appendChild(script);
        });
        D = window.WRAPPED;
        blobPromise = null;
      }
      status = next;
    } catch (error) {
      offline = true;
    }
    markBars();
    phone.classList.toggle('pending', !finished());
    if (pill && status) pill.textContent = `⏳ Собираю · ${Math.floor(status.percent * 100)}%`;
    refreshProgress();
  }

  async function pollLoop() {
    await pollOnce();
    setTimeout(pollLoop, status && status.finished && !offline ? 10000 : 1500);
  }

  function markBars() {
    bars.forEach((bar, i) => bar.hidden = finished() && !isReady(i));
  }

  const SHARING = ['share', 'open-sheet', 'copy-text', 'download', 'download-stories'];
  const actions = {
    share: () => { closeSheet(); return shareCard(); },
    'open-sheet': () => openSheet(),
    'close-sheet': () => closeSheet(),
    'copy-text': () => { closeSheet(); return copyText(); },
    'download-stories': () => downloadStories(),
    download: () => { closeSheet(); downloadCard(); },
    'model-order': () => {
      modelOrder = modelOrder === 'tokens' ? 'cost' : 'tokens';
      show(current);
      storyEl.querySelector('.sort-models')?.focus();
    },
    restart: () => show(0),
    watch: () => watch(),
    progress: () => showProgress(),
  };
  phone.addEventListener('click', (e) => {
    const button = e.target.closest('[data-action]');
    if (!button) return;
    if (button.id === 'sheet' && e.target.closest('[data-sheet]')) return;
    e.stopPropagation();
    if ((!D || early()) && SHARING.includes(button.dataset.action)) return;
    const action = actions[button.dataset.action];
    if (action) action();
  });

  function setPaused(value) {
    paused = value;
    phone.classList.toggle('paused', paused);
  }

  function tick(now) {
    requestAnimationFrame(tick);
    const dt = last ? Math.min(now - last, 250) : 0;
    last = now;
    if (paused || mode !== 'stories') return;
    elapsed += dt;
    const duration = stories[current].duration;
    fills[current].style.width = `${Math.min(100, (elapsed / duration) * 100)}%`;
    if (hold || elapsed < duration) return;
    const next = nextReady(current + 1, 1);
    try {
      if (next >= 0) show(next);
      else if (!finished()) showProgress();
      else elapsed = duration;
    } catch (error) {
      console.error('экран не отрисовался, пропускаю', error);
      if (next >= 0) current = next;
      elapsed = duration;
    }
  }

  let holdTimer = null;
  let held = false;
  const IGNORE_TAP = 'a, button, #sheet, .badge[data-badge], .badge-tip';
  phone.addEventListener('pointerdown', (e) => {
    if (mode === 'progress' || e.target.closest(IGNORE_TAP)) return;
    if (tipFor) return;
    held = false;
    holdTimer = setTimeout(() => { held = true; setPaused(true); }, 220);
  });
  phone.addEventListener('pointerup', (e) => {
    clearTimeout(holdTimer);
    if (mode === 'progress' || e.target.closest(IGNORE_TAP)) return;
    if (tipFor) { hideTip(); return; }
    if (held) { setPaused(false); return; }
    const rect = phone.getBoundingClientRect();
    const x = (e.clientX - rect.left) / rect.width;
    if (x < 0.3 || x > 0.7) go(x < 0.3 ? -1 : 1);
    else setPaused(!paused);
  });
  phone.addEventListener('pointerleave', () => { clearTimeout(holdTimer); if (held) setPaused(false); });
  document.addEventListener('keydown', (e) => {
    if (document.querySelector('#sheet.open') && e.key !== 'Escape') return;
    if (e.key === ' ' && e.target.closest('button')) return;
    if (e.key === 'ArrowRight') go(1);
    else if (e.key === 'ArrowLeft') go(-1);
    else if (e.key === ' ') { e.preventDefault(); setPaused(!paused); }
    else if (e.key === 'Escape') { hideTip(); closeSheet(); }
  });

  document.addEventListener('visibilitychange', () => { if (document.hidden) setPaused(true); });

  // ---------- подсказки к значкам: наведение мышью, тап на телефоне, фокус с клавиатуры ----------
  tip = document.createElement('div');
  tip.className = 'badge-tip';
  tip.id = 'badge-hint';
  tip.setAttribute('role', 'tooltip');
  phone.appendChild(tip);

  function badgeTipHtml(b) {
    const levels = (b.levels || []).map((label, i) => `
      <li class="${i < b.level ? 'got' : ''}"><span class="tip-stars">${'★'.repeat(i + 1)}</span><span>${esc(label)}</span></li>`).join('');
    const now = 'У тебя: ' + num(b.value);
    const next = b.level < 3 ? 'до следующей звезды — ' + num(Math.max(0, b.levels[b.level] - b.value)) : 'все три звезды';
    return `
      <div class="tip-head">${esc(b.emoji)} ${esc(b.title)}</div>
      ${b.about ? `<div class="tip-about">${esc(b.about)}</div>` : ''}
      ${levels ? `<ul class="tip-levels">${levels}</ul>` : ''}
      <div class="tip-have">${now} · ${next}</div>`;
  }

  function showTip(tile) {
    const b = (D.badges || [])[Number(tile.dataset.badge)];
    if (!b) return;
    if (!tipFor) pausedBeforeTip = paused;
    if (tipFor) tipFor.classList.remove('active');
    tipFor = tile;
    tile.setAttribute('aria-describedby', tip.id);
    tile.classList.add('active');
    tip.innerHTML = badgeTipHtml(b);
    tip.classList.add('on');
    setPaused(true);
    const box = phone.getBoundingClientRect();
    const rect = tile.getBoundingClientRect();
    const width = tip.offsetWidth;
    const height = tip.offsetHeight;
    const left = Math.min(Math.max(rect.left - box.left + rect.width / 2 - width / 2, 10), box.width - width - 10);
    let top = rect.bottom - box.top + 8;
    if (top + height > box.height - 10) top = rect.top - box.top - height - 8;
    tip.style.left = `${left}px`;
    tip.style.top = `${Math.max(10, top)}px`;
  }

  function hideTip() {
    if (!tipFor) return;
    tipFor.classList.remove('active');
    tipFor.removeAttribute('aria-describedby');
    tipFor = null;
    tip.classList.remove('on');
    setPaused(pausedBeforeTip);
  }

  phone.addEventListener('pointerover', (e) => {
    if (e.pointerType !== 'mouse') return;
    const tile = e.target.closest('.badge[data-badge]');
    if (tile && tile !== tipFor) showTip(tile);
  });
  phone.addEventListener('pointerout', (e) => {
    if (e.pointerType !== 'mouse' || !tipFor) return;
    const tile = e.target.closest('.badge[data-badge]');
    if (tile === tipFor && !tile.contains(e.relatedTarget)) hideTip();
  });
  phone.addEventListener('pointerup', (e) => {
    if (e.pointerType === 'mouse') return;
    const tile = e.target.closest('.badge[data-badge]');
    if (!tile) return;
    if (tile === tipFor) hideTip();
    else showTip(tile);
  });
  phone.addEventListener('focusin', (e) => {
    const tile = e.target.closest('.badge[data-badge]');
    if (tile && tile.matches(':focus-visible')) showTip(tile);
  });
  phone.addEventListener('focusout', (e) => {
    const tile = e.target.closest('.badge[data-badge]');
    if (tile && tile === tipFor) hideTip();
  });

  // ---------- снег ----------
  const canvas = document.getElementById('snow');
  const ctx = canvas.getContext('2d');
  let flakes = [];
  function resize() {
    const ratio = window.devicePixelRatio || 1;
    canvas.width = phone.clientWidth * ratio;
    canvas.height = phone.clientHeight * ratio;
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    flakes = Array.from({ length: 70 }, () => ({
      x: Math.random() * phone.clientWidth,
      y: Math.random() * phone.clientHeight,
      r: 0.6 + Math.random() * 2.2,
      s: 0.25 + Math.random() * 0.8,
      d: Math.random() * Math.PI * 2,
    }));
  }
  function snow() {
    const w = phone.clientWidth;
    const h = phone.clientHeight;
    ctx.clearRect(0, 0, w, h);
    ctx.fillStyle = 'rgba(255,255,255,0.75)';
    for (const f of flakes) {
      if (!paused) {
        f.y += f.s;
        f.d += 0.01;
        f.x += Math.sin(f.d) * 0.3;
        if (f.y > h + 5) { f.y = -5; f.x = Math.random() * w; }
      }
      ctx.beginPath();
      ctx.arc(f.x, f.y, f.r, 0, Math.PI * 2);
      ctx.fill();
    }
    requestAnimationFrame(snow);
  }
  window.addEventListener('resize', resize);

  // ---------- открытка ----------
  const fileName = () => `gh-wrapped-${D.year}.png`;

  let blobPromise = null;

  function shareText() {
    return D.shareText || ['Мой ' + D.year + ' на GitHub', ...stats().filter(([,v]) => v != null).map(([k,v]) => k + ' — ' + num(v))].join('\n');
  }
  function cardBlob() {
    if (!blobPromise) {
      blobPromise = new Promise((resolve, reject) => {
        cardCanvas().toBlob((blob) => (blob ? resolve(blob) : reject(new Error('toBlob failed'))), 'image/png');
      });
    }
    return blobPromise;
  }

  let toastTimer = null;
  function toast(text) {
    let el = document.getElementById('toast');
    if (!el) {
      el = document.createElement('div');
      el.id = 'toast';
      el.className = 'toast';
      phone.appendChild(el);
    }
    el.textContent = text;
    el.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove('show'), 2600);
  }

  async function shareCard() {
    setPaused(true);
    try {
      const blob = await cardBlob();
      const file = new File([blob], fileName(), { type: 'image/png' });
      if (navigator.canShare && navigator.canShare({ files: [file] })) {
        await navigator.share({ files: [file], title: `Мой ${D.year} на GitHub`, text: shareText() });
        return 'shared';
      }
      if (navigator.clipboard && window.ClipboardItem) {
        await navigator.clipboard.write([new ClipboardItem({ 'image/png': blob })]);
        toast('Открытка в буфере — вставь её в чат');
        return 'clipboard';
      }
      downloadCard();
      toast('Открытка скачана — прикрепи её к сообщению');
      return 'download';
    } catch (error) {
      if (error && error.name === 'AbortError') return 'cancelled';
      downloadCard();
      toast('Не вышло поделиться — открытка скачана');
      return 'fallback';
    } finally {
      setPaused(false);
    }
  }

  function openSheet() {
    let sheet = document.getElementById('sheet');
    if (!sheet) {
      sheet = document.createElement('div');
      sheet.id = 'sheet';
      sheet.className = 'sheet-backdrop';
      sheet.dataset.action = 'close-sheet';
      sheet.innerHTML = `
        <div class="sheet" data-sheet>
          <div class="sheet-title">Поделиться итогами</div>
          <button class="sheet-item" data-action="share"><span class="ic">⤴</span><span>Поделиться открыткой</span></button>
          <button class="sheet-item" data-action="copy-text"><span class="ic">📝</span><span>Скопировать текст</span></button>
          <button class="sheet-item" data-action="download"><span class="ic">⬇</span><span>Скачать открытку</span></button>
          <button class="sheet-cancel" data-action="close-sheet">Отмена</button>
        </div>`;
      phone.appendChild(sheet);
    }
    cardBlob();
    setPaused(true);
    requestAnimationFrame(() => sheet.classList.add('open'));
  }

  function closeSheet() {
    const sheet = document.getElementById('sheet');
    if (!sheet || !sheet.classList.contains('open')) return;
    sheet.classList.remove('open');
    setPaused(false);
  }

  async function copyText() {
    try {
      await navigator.clipboard.writeText(shareText());
      toast('Текст скопирован');
    } catch (error) {
      toast('Не удалось скопировать текст');
    }
  }

  function downloadCard() {
    const link = document.createElement('a');
    link.download = fileName();
    link.href = cardCanvas().toDataURL('image/png');
    link.click();
  }

  function updateArchiveStatus(message) {
    archiveStatus = message;
    const button = storyEl.querySelector('[data-action="download-stories"]');
    if (!button) return;
    button.setAttribute('aria-disabled', String(archiveBusy));
    storyEl.querySelector('.archive-status').textContent = message;
  }

  async function downloadStories() {
    if (archiveBusy) return;
    archiveBusy = true;
    const frame = document.createElement('iframe');
    try {
      const visibleStories = selected().map(i => stories[i]);
      const original = D, github = {...gh()};
      github.projects = github.projects?.map(([project, count, hidden]) =>
        [hidden ? 'Приватный проект' : project.split('/').pop(), count]);
      for (const key of ['incoming', 'outgoing', 'mutual']) {
        github[key] = github[key]?.map(([, ...counts], i) => ['Участник ' + (i + 1), ...counts]);
      }
      const pages = [];
      try {
        D = {...D, name: 'Ты', github: {...github, joined: null},
          extras: D.extras?.map(([, count], i) => ['Инструмент ' + (i + 1), count])};
        for (const story of visibleStories) pages.push(story.render());
      } finally {
        D = original;
      }
      const name = 'gh-wrapped-' + D.year + '.zip';
      const width = 432, height = 768;
      // Use the real story markup and stylesheet in a separate portrait viewport.
      // No page navigation, replay, localStorage writes or network resources.
      frame.title = 'Подготовка слайдов';
      frame.setAttribute('aria-hidden', 'true');
      frame.inert = true;
      frame.tabIndex = -1;
      frame.className = 'archive-workspace';
      frame.style.width = width + 'px';
      frame.style.height = height + 'px';
      document.body.appendChild(frame);
      const doc = frame.contentDocument;
      doc.documentElement.lang = document.documentElement.lang;
      const style = doc.createElement('style');
      const sheet = document.querySelector('head > link[href="style.css"], head > style').sheet;
      style.textContent = Array.from(sheet.cssRules, r => r.cssText).join('\n');
      doc.head.appendChild(style);
      const surface = doc.createElement('div');
      surface.className = 'phone archive-frame';
      doc.body.appendChild(surface);
      if (canvas.width && canvas.height && getComputedStyle(canvas).display !== 'none') {
        const snowLayer = canvas.cloneNode(false);
        snowLayer.removeAttribute('id');
        snowLayer.getContext('2d').drawImage(canvas, 0, 0);
        surface.appendChild(snowLayer);
      }
      const page = doc.createElement('div');
      page.className = 'story';
      surface.appendChild(page);
      const files = Object.create(null);
      for (let i = 0; i < pages.length; i++) {
        updateArchiveStatus(`Готовлю слайд ${i + 1} из ${pages.length}…`);
        page.innerHTML = pages[i];
        const title = page.querySelector('.kicker').textContent;
        const image = await window.html2canvas(surface, {
          width, height, windowWidth: width, windowHeight: height, scale: 2.5,
          logging: false, backgroundColor: '#0b1530',
        });
        const png = await new Promise((resolve, reject) => image.toBlob(
          blob => blob ? resolve(blob) : reject(new Error('PNG encoding failed')), 'image/png'));
        image.width = image.height = 0;
        files[String(i + 1).padStart(2, '0') + ' - ' + title + '.png'] = new Uint8Array(await png.arrayBuffer());
      }
      // PNG is already compressed; store the entries without deflating them again.
      const zip = new Blob([window.fflate.zipSync(files, {level: 0})], {type: 'application/zip'});
      const link = document.createElement('a');
      link.download = name;
      link.href = URL.createObjectURL(zip);
      try {
        document.body.appendChild(link);
        link.click();
      } finally {
        link.remove();
        setTimeout(() => URL.revokeObjectURL(link.href), 60000);
      }
      archiveStatus = `Архив готов. Слайдов: ${pages.length}.`;
    } catch (error) {
      console.error('Не удалось собрать архив слайдов', error);
      archiveStatus = 'Не удалось скачать архив. Попробуй ещё раз.';
    } finally {
      frame.remove();
      archiveBusy = false;
      updateArchiveStatus(archiveStatus);
    }
  }

  function cardCanvas() {
    const card = document.createElement('canvas');
    card.width = 1080;
    card.height = 1920;
    const g = card.getContext('2d');
    const bg = g.createLinearGradient(0,0,1080,1920);
    bg.addColorStop(0,'#1d3760');
    bg.addColorStop(1,'#080e20');
    g.fillStyle = bg;
    g.fillRect(0,0,1080,1920);
    const line = (s,x,y,size,color,width=920) => {
      g.fillStyle = color;
      g.font = '600 ' + size + 'px system-ui';
      g.fillText(s,x,y,width);
    };
    line('МОЙ ' + D.year + ' НА GITHUB',80,160,40,'#f6c453');
    line('GitHub',80,365,136,'#fff');
    if (D.persona) line(D.persona.emoji + ' ' + D.persona.title,80,480,48,'#bfe3ff');
    postcardStats().forEach(([k,v],i) => {
      const x = 80+(i%2)*480, y = 735+Math.floor(i/2)*216;
      line(v,x,y,88,'#fff',430);
      line(k,x,y+66,40,'#bfe3ff',430);
    });
    badges().forEach((b,i) => {
      const x = 94+(i%5)*184, y = 1450+Math.floor(i/5)*154;
      line(b.emoji,x,y,72,'#fff');
      line('★'.repeat(b.level)+'☆'.repeat(3-b.level),x,y+43,29,'#f6c453');
    });
    return card;
  }
  async function startLive() {
    showProgress();
    await pollOnce();
    const asked = params.has('story') ? Number(params.get('story')) : null;
    const spot = loadSpot();
    // Пока идёт сбор, страница сама на слайды не уходит: открываются по кнопке «Смотреть» с того же места.
    if (spot && Number.isInteger(spot.story)) current = spot.story;
    if (asked != null && nextReady(asked, 1) >= 0) show(asked);
    else if (finished() && params.get('view') !== 'progress' && spot && spot.mode === 'stories' && nextReady(spot.story, 1) >= 0) show(spot.story);
    else showProgress();
    setTimeout(pollLoop, 1500);
  }

  resize();
  if (!matchMedia('(prefers-reduced-motion: reduce)').matches) snow();
  window.__wrappedShow = show;
  window.__wrapped = {
    durations: stories.map((s) => s.duration), show, showProgress, shareCard, shareText, cardBlob, cardCanvas,
    openSheet, closeSheet, status: () => status, mode: () => mode, ready: () => stories.map((_, i) => isReady(i)),
  };
  if (LIVE) startLive();
  else show(params.has('story') ? Number(params.get('story')) || 0 : loadSpot()?.story || 0);
  requestAnimationFrame(tick);
})();
