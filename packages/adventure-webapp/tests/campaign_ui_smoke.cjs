const fs = require('fs');
const vm = require('vm');
const elements = new Map();
function el(id){
  if(!elements.has(id)) elements.set(id,{id,value:'',checked:false,files:[],selectedOptions:[],style:{},dataset:{},textContent:'',innerHTML:'',appendChild(){},addEventListener(){},classList:{add(){},remove(){}}});
  return elements.get(id);
}
const requests=[];
const winter={result:'escaped',events:[{type:'incident',scene:1,tables:{situation:{value:'<unsafe>'},location:{value:'road'},complication:{value:'storm'}}},{type:'return',resolve:3},{type:'challenge',name:'slippery ice',dice:[1,1],successes:0,critical_failure:true,resolve_lost:2,outcome_text:'The hero falls.'},{type:'epilogue',truck_keys:true,horde_effort:0,twist_faces:[1,2]}]};
const gangster={result:'completed',assignment:{objective:'find clue',location:'station',complication:'police'},turns:[{stage:'lead',picked:'obvious',descriptions:{obvious:'Ask contact'},roll:{dice:[2,6]},outcome:'success'}],twist:{faces:[1,2],prompt:'<signal>'}};
const context={document:{getElementById:el,createElement:()=>({value:'',textContent:''}),querySelectorAll:()=>[],body:{dataset:{}}},window:{},console,setTimeout,clearTimeout,alert:()=>{},fetch:async(url,opts)=>{if(url==='/api/templates')return {ok:true,text:async()=>JSON.stringify([])};if(url==='/api/campaigns/dead-of-winter/challenges')return {ok:true,text:async()=>JSON.stringify(['slippery ice','cold weather'])};if(url==='/api/campaigns/goblin-gangsters/methods')return {ok:true,text:async()=>JSON.stringify({lead:['records','contacts'],complication:['response']})};requests.push({url,body:JSON.parse(opts.body)});return {ok:true,text:async()=>JSON.stringify(url.includes('dead-of-winter')?winter:gangster)}}};
vm.createContext(context);
vm.runInContext(fs.readFileSync(process.argv[2], 'utf8'),context);
(async()=>{
  el('campaign-kind').value='dead-of-winter';el('campaign-seed').value='42';el('campaign-name').value='Alex';el('campaign-trait').value='brawny';el('campaign-style').value='ranged';
  await context.loadWinterChallenges();el('winter-outside').selectedOptions=[{value:'slippery ice'}];
  await context.runCampaign();
  if(requests[0].url!=='/api/campaigns/dead-of-winter/auto'||requests[0].body.character.name!=='Alex'||requests[0].body.options.outside_challenges[0]!=='slippery ice') throw Error('winter request');
  if(!el('campaign-result').innerHTML.includes('&lt;unsafe&gt;')||!el('campaign-result').innerHTML.includes('remaining: 0')||!el('campaign-result').innerHTML.includes('critical failure')||!el('campaign-result').innerHTML.includes('returns with 3 resolve')) throw Error('winter rendering');
  await context.loadCampaignMethods();
  el('campaign-kind').value='goblin-gangsters';el('campaign-difficulty').value='5';
  el('campaign-matching').selectedOptions=[{value:'records'}];el('campaign-dangerous').selectedOptions=[{value:'response'}];await context.runCampaign();
  if(requests[1].url!=='/api/campaigns/goblin-gangsters/auto'||'style' in requests[1].body.character||requests[1].body.options.matching_methods[0]!=='records'||requests[1].body.options.dangerous_methods[0]!=='response') throw Error('gangster request');
  if(!el('campaign-result').innerHTML.includes('Mission completed')||!el('campaign-result').innerHTML.includes('Ask contact')||!el('campaign-result').innerHTML.includes('&lt;signal&gt;')) throw Error('gangster rendering');
  const count=requests.length;
  el('campaign-flavor').files=[{text:async()=>'{bad json'}];
  await context.runCampaign();
  if(requests.length!==count||!el('campaign-error').textContent||el('btn-campaign').disabled) throw Error('invalid flavour handling');
  console.log('Both campaign form submissions, result rendering, and invalid flavour handling passed.');
})().catch(e=>{console.error(e);process.exitCode=1});
