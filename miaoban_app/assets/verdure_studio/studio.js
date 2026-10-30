import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { STLLoader } from 'three/addons/loaders/STLLoader.js';
import { applyVisibility, loadVisibility, PART_VISIBILITY_KEY, REMOVABLE_PARTS, centerAssembly, fitCamera, createPetInteraction } from '../../../verdure-emo-studio/src/mobile/pet-interaction.js';

const MODEL = './models/verdure-emo-v2/';
const PARTS = [['head','头部'],['earLeft','左耳机'],['earRight','右耳机'],['bow','蝴蝶结'],['body','后壳'],['legLeft','左腿'],['legRight','右腿'],['footLeft','左脚'],['footRight','右脚']];
const EMOTIONS = { idle:'微笑', happy:'开心', sad:'难过', angry:'生气', surprised:'惊讶', sleepy:'困倦' };
const FINISH = { matte:[.76,.03,0], gloss:[.23,.06,.65], metal:[.32,.82,.2] };
const recipe = (head, ear, bow, leg, foot) => Object.fromEntries(PARTS.map(([id]) => [id,{ color: id === 'head' || id === 'body' ? head : id.startsWith('ear') ? ear : id === 'bow' ? bow : id.startsWith('leg') ? leg : foot, finish:'gloss' }]));
const PRESETS = [{name:'粉色',skin:recipe('#efb8c6','#fff1e5','#cf7496','#fff1e5','#eaaac1')},{name:'蓝白',skin:recipe('#e7eef9','#5186ee','#8db8ff','#ccd8ed','#3b69bd')},{name:'薄荷',skin:recipe('#bce5d4','#e8f8ed','#4c9c88','#eff8f2','#6bb4a0')},{name:'奶油',skin:recipe('#eee3cd','#c9b9a0','#e5ad82','#f7efdf','#b5a18b')},{name:'黑金',skin:recipe('#252b37','#b79a5b','#e1bb6d','#3e4551','#ad8a49')}];
let skin = structuredClone(PRESETS[1].skin);
try { const saved=JSON.parse(localStorage.getItem('verdure-emo-v2-skin')); for(const [id] of PARTS) { if (/^#[0-9a-f]{6}$/i.test(saved?.[id]?.color) && saved[id].finish in FINISH) skin[id]=saved[id]; } } catch { /* Keep defaults. */ }
let selected = 'head'; let emotion = 'idle'; let spinning = false;
let visibility = loadVisibility(), modelSphere = null, petMode = true, lastFrame = 0;
const rig = new Map();
const materials = new Map();

function makeMaterial(spec) { const [roughness, metalness, clearcoat] = FINISH[spec.finish]; return new THREE.MeshPhysicalMaterial({ color:spec.color, roughness, metalness, clearcoat, clearcoatRoughness:roughness*.5 }); }
function apply(material, spec) { const [roughness, metalness, clearcoat] = FINISH[spec.finish]; material.color.set(spec.color); material.roughness=roughness; material.metalness=metalness; material.clearcoat=clearcoat; material.needsUpdate=true; }
function splitX(geometry) { const p=geometry.getAttribute('position'), n=geometry.getAttribute('normal'), bins=[[],[]], normals=[[],[]]; for(let i=0;i<p.count;i+=3){const bin=(p.getX(i)+p.getX(i+1)+p.getX(i+2))/3<0?0:1;for(let j=i;j<i+3;j++){bins[bin].push(p.getX(j),p.getY(j),p.getZ(j));normals[bin].push(n.getX(j),n.getY(j),n.getZ(j));}} return bins.map((points,index)=>{const result=new THREE.BufferGeometry();result.setAttribute('position',new THREE.Float32BufferAttribute(points,3));result.setAttribute('normal',new THREE.Float32BufferAttribute(normals[index],3));return result;}); }

const stage=document.querySelector('#stage'); const loading=document.querySelector('#loading'); const loadText=document.querySelector('#load-text');
const scene=new THREE.Scene(); scene.background=new THREE.Color('#edf5f6'); scene.fog=new THREE.Fog('#edf5f6',10,22);
const camera=new THREE.PerspectiveCamera(35,1,.05,100); camera.position.set(4.8,3.35,6.4);
const renderer=new THREE.WebGLRenderer({antialias:true,powerPreference:'high-performance'}); renderer.setPixelRatio(Math.min(devicePixelRatio,2)); renderer.outputColorSpace=THREE.SRGBColorSpace; renderer.toneMapping=THREE.ACESFilmicToneMapping; renderer.shadowMap.enabled=true; renderer.shadowMap.type=THREE.PCFSoftShadowMap; stage.prepend(renderer.domElement);
const controls=new OrbitControls(camera,renderer.domElement); controls.enableDamping=true; controls.enablePan=false; controls.minDistance=3.5; controls.maxDistance=11; controls.target.set(0,1.42,0); controls.autoRotate=true; controls.autoRotateSpeed=.7;
scene.add(new THREE.HemisphereLight('#ffffff','#57717a',2.3)); const key=new THREE.DirectionalLight('#fff8ed',5.4);key.position.set(4,7,5);key.castShadow=true;key.shadow.mapSize.set(1024,1024);scene.add(key);const rim=new THREE.DirectionalLight('#71d7e7',2.2);rim.position.set(-5,3,-4);scene.add(rim);
const floor=new THREE.Mesh(new THREE.CircleGeometry(5.4,72),new THREE.MeshStandardMaterial({color:'#dfeaec',roughness:.92}));floor.rotation.x=-Math.PI/2;floor.receiveShadow=true;scene.add(floor);
const pose=new THREE.Group();scene.add(pose);
const root=new THREE.Group();root.rotation.x=-Math.PI/2;root.scale.setScalar(.025);root.position.y=2.225;pose.add(root);
for(const [id] of PARTS) materials.set(id,makeMaterial(skin[id]));
const screenMat=new THREE.MeshPhysicalMaterial({color:'#050a16',roughness:.12,metalness:.08,clearcoat:1});
// The printable front panel is a bracket; add the LCD glass inside its aperture.
const glassShape=new THREE.Shape();
glassShape.moveTo(-21,-25);glassShape.lineTo(21,-25);glassShape.quadraticCurveTo(30,-25,30,-16);glassShape.lineTo(30,16);glassShape.quadraticCurveTo(30,25,21,25);glassShape.lineTo(-21,25);glassShape.quadraticCurveTo(-30,25,-30,16);glassShape.lineTo(-30,-16);glassShape.quadraticCurveTo(-30,-25,-21,-25);
const glass=new THREE.Mesh(new THREE.ShapeGeometry(glassShape,16),screenMat);glass.position.set(0,-35.6,-5);glass.rotation.x=Math.PI/2;root.add(glass);
const canvas=document.createElement('canvas');canvas.width=1000;canvas.height=680;const ctx=canvas.getContext('2d');const faceTexture=new THREE.CanvasTexture(canvas);faceTexture.colorSpace=THREE.SRGBColorSpace;const faceMat=new THREE.MeshBasicMaterial({map:faceTexture,transparent:true,depthWrite:false,toneMapped:false,side:THREE.DoubleSide});const face=new THREE.Mesh(new THREE.PlaneGeometry(50,34),faceMat);face.position.set(0,-35.7,-5);face.rotation.x=Math.PI/2;face.renderOrder=10;root.add(face);let faceImage=new Image();
function displayEmotion(id){faceImage=new Image();faceImage.src=`./emotes/${id}.webp`;}
function setEmotion(id){emotion=id;displayEmotion(id);document.querySelectorAll('#emotions button').forEach(button=>button.classList.toggle('active',button.dataset.emotion===id));}
function add(geometry,material,id,file='') {
  const mesh=new THREE.Mesh(geometry,material);mesh.castShadow=true;mesh.receiveShadow=true;
  mesh.userData.removable=file.startsWith('star-')?'stars':file.startsWith('antenna-')?'antennas':id==='screen'?null:id;
  const pivot=id==='bow'?[0,0,34]:id.startsWith('leg')?[id==='legLeft'?23:-23,0,-42]:id.startsWith('foot')?[id==='footLeft'?23:-23,0,-65]:null;
  if(pivot){const joint=new THREE.Group();joint.position.set(...pivot);mesh.position.set(...pivot.map(v=>-v));joint.add(mesh);root.add(joint);rig.set(id,joint);}else root.add(mesh);
}
const reactionFaces={held:'question',shaken:'shocked',balance:'shocked',petted:'laugh',dance:'laugh',recover:'smile',nod:'smile'};
const pet=createPetInteraction({element:renderer.domElement,camera,controls,pose,assembly:root,rig,onReaction:name=>displayEmotion(reactionFaces[name]||emotion)});
const loader=new STLLoader(); const loadList=[['head.stl','head'],['rear.stl','body'],['bow.stl','bow'],['star-left.stl','earLeft'],['star-right.stl','earRight'],['antenna-left.stl','earLeft'],['antenna-right.stl','earRight'],['leg-left.stl','legLeft'],['leg-right.stl','legRight'],['foot-left.stl','footLeft'],['foot-right.stl','footRight']];
Promise.all(loadList.map(async([file,id])=>{const geometry=await loader.loadAsync(MODEL+file);add(geometry,materials.get(id),id,file);loadText.textContent=file;})).then(async()=>{
  add(await loader.loadAsync(MODEL+'panel.stl'),screenMat,'screen');
  const headphones=await loader.loadAsync(MODEL+'headphones.stl');const [right,left]=splitX(headphones);headphones.dispose();
  add(right,materials.get('earRight'),'earRight');add(left,materials.get('earLeft'),'earLeft');
  for(const side of ['Left','Right']){root.updateWorldMatrix(true,true);rig.get('leg'+side).attach(rig.get('foot'+side));}
  modelSphere=centerAssembly(root);floor.position.y=-modelSphere.radius*.85;
  applyVisibility(root,visibility);fitCamera(camera,controls,modelSphere);loading.remove();
}).catch(error=>{loadText.textContent=`无法加载：${error.message}`;});
function resize(){const w=stage.clientWidth,h=stage.clientHeight;renderer.setSize(w,h,false);camera.aspect=w/h;camera.updateProjectionMatrix();if(modelSphere)fitCamera(camera,controls,modelSphere);}new ResizeObserver(resize).observe(stage);resize();
function tick(time){requestAnimationFrame(tick);if(time-lastFrame<32||document.hidden)return;const dt=Math.min((time-lastFrame)/1000,.05);lastFrame=time;
  if(faceImage.complete&&faceImage.naturalWidth){const ratio=Math.min(canvas.width/faceImage.naturalWidth,canvas.height/faceImage.naturalHeight);const w=faceImage.naturalWidth*ratio,h=faceImage.naturalHeight*ratio;ctx.clearRect(0,0,canvas.width,canvas.height);ctx.drawImage(faceImage,(canvas.width-w)/2,(canvas.height-h)/2,w,h);faceTexture.needsUpdate=true;}
  if(modelSphere)pet.update(dt,time,emotion);controls.update();renderer.render(scene,camera);
}setEmotion('idle');requestAnimationFrame(tick);
function renderComponents(){const host=document.querySelector('#component-list');host.innerHTML=REMOVABLE_PARTS.map(([id,name])=>`<label><input type="checkbox" data-component="${id}" ${visibility[id]?'checked':''}>${name}</label>`).join('');host.querySelectorAll('input').forEach(input=>input.onchange=()=>{visibility[input.dataset.component]=input.checked;applyVisibility(root,visibility);localStorage.setItem(PART_VISIBILITY_KEY,JSON.stringify(visibility));});}
document.querySelector('#restore-parts').onclick=()=>{visibility=Object.fromEntries(REMOVABLE_PARTS.map(([id])=>[id,true]));applyVisibility(root,visibility);localStorage.setItem(PART_VISIBILITY_KEY,JSON.stringify(visibility));renderComponents();};renderComponents();
function setMode(value){petMode=value;pet.setEnabled(value);spinning=false;controls.autoRotate=false;document.querySelector('#rotate').classList.remove('active');document.querySelector('#rotate').textContent='自动旋转';document.querySelector('#mode').textContent=value?'切换旋转查看':'切换触摸互动';document.querySelector('#interaction-hint').textContent=value?'点一点 · 拖动陪它玩 · 松手归位':'拖动旋转 · 双指缩放';if(modelSphere)fitCamera(camera,controls,modelSphere);}
document.querySelector('#mode').onclick=()=>setMode(!petMode);
document.querySelectorAll('#actions button').forEach(button=>button.onclick=()=>{setMode(true);pet.play(button.dataset.action,2500);});
window.verdureStudio={inspect:()=>({ready:!!modelSphere,visibility, ...pet.inspect()}),configuration:()=>({skin,parts:visibility})};
function notifyDesktop(){window.DesktopPetConfig?.postMessage('changed');}
// The native floating WebView has its own secure asset origin. Send explicit
// configuration updates rather than assuming its localStorage is shared.
document.querySelector('#component-list').addEventListener('change',notifyDesktop);
document.querySelector('#restore-parts').addEventListener('click',notifyDesktop);
function save(){localStorage.setItem('verdure-emo-v2-skin',JSON.stringify(skin));notifyDesktop();}
function renderControls(){const parts=document.querySelector('#parts');parts.innerHTML=PARTS.map(([id,name])=>`<button class="${id===selected?'active':''}" data-part="${id}">${name}</button>`).join('');parts.querySelectorAll('button').forEach(button=>button.onclick=()=>{selected=button.dataset.part;renderControls();});const spec=skin[selected];document.querySelector('#part-label').textContent=PARTS.find(([id])=>id===selected)[1];document.querySelector('#hex-label').textContent=spec.color.toUpperCase();document.querySelector('#colour').value=spec.color;document.querySelector('#hex').value=spec.color.toUpperCase();document.querySelectorAll('#finishes button').forEach(button=>button.classList.toggle('active',button.dataset.finish===spec.finish));}
document.querySelector('#colour').oninput=event=>{skin[selected].color=event.target.value;apply(materials.get(selected),skin[selected]);save();renderControls();};document.querySelector('#hex').onchange=event=>{if(/^#[0-9a-f]{6}$/i.test(event.target.value)){skin[selected].color=event.target.value;apply(materials.get(selected),skin[selected]);save();}renderControls();};document.querySelectorAll('#finishes button').forEach(button=>button.onclick=()=>{skin[selected].finish=button.dataset.finish;apply(materials.get(selected),skin[selected]);save();renderControls();});
const emotionEl=document.querySelector('#emotions');emotionEl.innerHTML=Object.entries(EMOTIONS).map(([id,name])=>`<button data-emotion="${id}"><img src="./emotes/${id}.webp" alt="" /><span>${name}</span></button>`).join('');emotionEl.querySelectorAll('button').forEach(button=>button.onclick=()=>setEmotion(button.dataset.emotion));
const presetEl=document.querySelector('#presets');presetEl.innerHTML=PRESETS.map((preset,index)=>`<button style="--shell:${preset.skin.head.color};--accent:${preset.skin.earLeft.color}" data-index="${index}">${preset.name}</button>`).join('');presetEl.querySelectorAll('button').forEach(button=>button.onclick=()=>{skin=structuredClone(PRESETS[Number(button.dataset.index)].skin);for(const [id,mat] of materials)apply(mat,skin[id]);save();renderControls();});
document.querySelector('#reset').onclick=()=>{pet.reset();if(modelSphere)fitCamera(camera,controls,modelSphere);};document.querySelector('#rotate').onclick=event=>{if(petMode)setMode(false);spinning=!spinning;controls.autoRotate=spinning;event.currentTarget.classList.toggle('active',spinning);event.currentTarget.textContent=spinning?'停止旋转':'自动旋转';};renderControls();
