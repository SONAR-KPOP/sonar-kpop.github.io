// AST-guided patch. No original source or binding values are printed.
const fs=require('node:fs'),acorn=require(process.env.SONAR_ACORN);
const [src,extension,dest,binding,bindingNamesJson]=process.argv.slice(2);
const source=fs.readFileSync(src,'utf8');
const fail=code=>{console.error(code);process.exit(1)};
if(source.includes('__sonarFeedPaths'))fail('ALREADY_PATCHED');
let ast;try{ast=acorn.parse(source,{ecmaVersion:'latest',sourceType:'module'})}catch{fail('SOURCE_PARSE_FAILED')}
const ext=fs.readFileSync(extension,'utf8'), candidates=[];
for(const node of ast.body){
 if(node.type==='ExportDefaultDeclaration'){
  if(['FunctionDeclaration','ClassDeclaration'].includes(node.declaration.type))fail('DEFAULT_FUNCTION_OR_CLASS');
  candidates.push({start:node.start,end:node.end,expression:source.slice(node.declaration.start,node.declaration.end),rest:''});
 }
 if(node.type==='ExportNamedDeclaration'&&!node.source){
  const defaults=node.specifiers.filter(s=>s.exported.name==='default'||s.exported.value==='default');
  if(defaults.length){const rest=node.specifiers.filter(s=>!defaults.includes(s));candidates.push({start:node.start,end:node.end,expression:defaults[0].local.name,rest:rest.length?'export {'+rest.map(s=>source.slice(s.start,s.end)).join(',')+'};':''});}
 }
}
let code,mode;
if(candidates.length===1){
 const c=candidates[0];
 // Appending the alias avoids touching a lexical declaration before it initializes.
 code=source.slice(0,c.start)+c.rest+source.slice(c.end)+'\nconst __sonarOriginalReceiver = '+c.expression+';\n'+ext+
 '\nexport default {...__sonarOriginalReceiver, async fetch(request, env, ctx) { const path=new URL(request.url).pathname; if(__sonarFeedPaths.has(path))return __sonarFeedRoute(request,env['+JSON.stringify(binding)+'],env.SONAR_FEED_WRITE_TOKEN); return __sonarOriginalReceiver.fetch.call(__sonarOriginalReceiver,request,env,ctx); }};\n';
 mode='MODULE';
}else if(candidates.length===0){
 // Restricted legacy adapter: only simple, top-level fetch/scheduled registrations.
 // This creates a candidate version only; the deployment script will not send
 // production traffic to a migrated legacy script without a separate review.
 const events=[];
 const registrations=new Set();
 for(const node of ast.body){
  const call=node.type==='ExpressionStatement'?node.expression:null;
  if(call?.type!=='CallExpression')continue;
  const callee=call.callee;
  if(callee.type!=='Identifier'||callee.name!=='addEventListener')continue;
  const event=call.arguments[0]?.value;
  if(!['fetch','scheduled'].includes(event)||call.arguments.length!==2||events.includes(event))fail('LEGACY_UNSUPPORTED_EVENT');
  events.push(event);registrations.add(call);
 }
 if(!events.includes('fetch'))fail('NO_RECOGNIZED_FETCH_HANDLER');
 function walk(node){
  if(!node||typeof node!=='object')return;
  if(node.type==='ImportDeclaration'||node.type.startsWith('Export'))fail('LEGACY_MIXED_MODULE');
  if(node.type==='Identifier'&&['globalThis','self','onfetch','onscheduled','removeEventListener','dispatchEvent','importScripts','eval'].includes(node.name))fail('LEGACY_GLOBAL_ACCESS_REVIEW_REQUIRED');
  if(node.type==='Identifier'&&node.name==='addEventListener'&&!registrations.has(ast.body.find(n=>n.expression?.callee===node)?.expression))fail('LEGACY_DYNAMIC_LISTENER');
  if(node.type==='ThisExpression')fail('LEGACY_THIS_REVIEW_REQUIRED');
  for(const value of Object.values(node)){if(Array.isArray(value))value.forEach(walk);else if(value&&typeof value==='object')walk(value);}
 }
 walk(ast);
 const names=JSON.parse(bindingNamesJson||'[]');
 if(!Array.isArray(names)||!names.every(n=>/^[A-Za-z_$][\w$]*$/.test(n)&&!n.startsWith('__sonar')))fail('LEGACY_BINDING_NAME_UNSUPPORTED');
 const env=names.map(n=>'const '+n+'=__sonarEnv['+JSON.stringify(n)+'];').join('\n');
 const legacy='function __sonarLegacy(__sonarEnv){\n"use strict";\nconst __sonarHandlers=Object.create(null);\nconst addEventListener=(type,handler)=>{if(__sonarHandlers[type]||typeof handler!=="function")throw Error("Unsupported listener");__sonarHandlers[type]=handler;};\n'+env+'\n'+source+'\nreturn __sonarHandlers;\n}\n';
 const fetch='async fetch(request,env,ctx){if(__sonarFeedPaths.has(new URL(request.url).pathname))return __sonarFeedRoute(request,env['+JSON.stringify(binding)+'],env.SONAR_FEED_WRITE_TOKEN);const handlers=__sonarLegacy(env);let response;const event={request,respondWith(v){if(response!==undefined)throw Error("Duplicate respondWith");response=Promise.resolve(v);},waitUntil:p=>ctx.waitUntil(p),passThroughOnException:()=>ctx.passThroughOnException()};await handlers.fetch(event);if(response===undefined)throw Error("No response");return response;}';
 const scheduled=events.includes('scheduled')?',async scheduled(controller,env,ctx){const handler=__sonarLegacy(env).scheduled;await handler({cron:controller.cron,scheduledTime:controller.scheduledTime,waitUntil:p=>ctx.waitUntil(p),noRetry:()=>controller.noRetry()});}':'';
 code=legacy+ext+'\nexport default {'+fetch+scheduled+'};\n';mode='LEGACY_STAGE_ONLY';
}else fail('MULTIPLE_DEFAULT_EXPORTS');
try{acorn.parse(code,{ecmaVersion:'latest',sourceType:'module'})}catch{fail('PATCH_PARSE_FAILED')}
fs.writeFileSync(dest,code,{mode:0o600});console.log(mode);
