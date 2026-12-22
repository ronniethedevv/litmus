const {chromium}=require('playwright');(async()=>{const b=await chromium.launch();const p=await b.newPage({viewport:{width:1920,height:1080}});
for(let i=0;i<8;i++){await p.goto('file://'+process.cwd()+'/slides.html#'+i);await p.reload();await p.screenshot({path:`s${i}.png`});}await b.close()})();
