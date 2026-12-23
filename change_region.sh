#!/bin/sh
# Based on change_region.sh from https://github.com/lennylxx/lg-geolock-bypass
# Copyright (c) 2026 lennylxx, MIT License (see LICENSE).
# Changed: replies are checked strictly, 'read' and 'verify' report failures, a write is confirmed by reading it back.
#
# LG webOS TV Region Change Script
# Writes area option directly to NVRAM via lowlevelstorage service,
# bypassing factorymanager's geolock permission check.
#
# Tested on: LG OLED77C5PUA, webOS 10.3.0, firmware 33.30.97

NODE_PATH=/usr/lib/node_modules:/usr/lib/nodejs
export NODE_PATH

# The webos-service node module requires pmloglib, which isn't available
# in the prisoner shell. This in-memory stub satisfies the dependency
# without creating a file.
NODE_BOOTSTRAP='
var Module=require("module"),originalLoad=Module._load;
function noop(){}
function logger(){return{log:noop,info:noop,warning:noop,error:noop};}
var pmloglib={log:noop,info:noop,warning:noop,error:noop,Console:logger,Context:logger};
Module._load=function(request,parent,isMain){
  if(request==="pmloglib")return pmloglib;
  return originalLoad.apply(this,arguments);
};
function createHandle(pb){
  try{return new pb.Handle("");}
  catch(singleArgumentError){
    try{return new pb.Handle("",true);}
    catch(twoArgumentError){
      throw new Error("Unable to create palmbus Handle; single argument: "+
        singleArgumentError.message+"; two arguments: "+twoArgumentError.message);
    }
  }
}'

# Validate storage replies before printing a read or continuing to secondary settings.
# JSON.parse validates syntax but silently keeps the last duplicate field.
REPLY_CHECK='
function uniqueReply(raw){
  var data=JSON.parse(raw), objects=[], token;
  var tokens=/"(?:\\.|[^"\\])*"\s*:?|[{}]/g;
  while((token=tokens.exec(raw))!==null){
    var text=token[0];
    if(text==="{")objects.push(Object.create(null));
    else if(text==="}")objects.pop();
    else if(text.charAt(text.length-1)===":"){
      var key=JSON.parse(text.slice(0,-1)), keys=objects[objects.length-1];
      if(keys[key])throw new Error("Duplicate field");
      keys[key]=true;
    }
  }
  return data;
}
'
STORAGE_CHECK='function storageValue(raw){
  var data=uniqueReply(raw);
  if(!data || data.returnValue!==true || !Array.isArray(data.dbgroups) ||
     data.dbgroups.length!==1)return null;
  var group=data.dbgroups[0];
  if(!group || (group.dbid!==undefined && group.dbid!=="factory") || !group.items)return null;
  var value=group.items.contiArea2All;
  if((typeof value!=="number" && typeof value!=="string") ||
     !/^[0-9]{1,5}$/.test(String(value)) || Number(value)>65535)return null;
  return value;
}'

# Read contiArea2All from NVRAM via lowlevelstorage and decode the bit fields
read_area() {
    node -e "$NODE_BOOTSTRAP$REPLY_CHECK$STORAGE_CHECK"'
var pb=require("palmbus"),h=createHandle(pb);
h.call("luna://com.webos.service.lowlevelstorage/getData",
  JSON.stringify({dbgroups:[{dbid:"factory",items:["contiArea2All"]}]}))
.on("response",function(m){
  var v=null;
  try{v=storageValue(m.payload());}catch(e){}
  if(v!==null){
    v=Number(v);
    console.log("Current area option: "+v);
    console.log("  continentIdx:     "+(v&0x7F));
    console.log("  languageCountry:  "+((v>>7)&0x1F));
    console.log("  hwSettingGroup:   "+((v>>12)&0xF));
  } else {
    console.log("Error: Invalid or rejected area read");
    return process.exit(1);
  }
  process.exit(0);
});
setTimeout(function(){process.exit(1);},5000);'
}

# Write contiArea2All to NVRAM via lowlevelstorage/setData
# This bypasses factorymanager's internal permission check (geolock)
write_area() {
    AREA="$1"
    node -e "$NODE_BOOTSTRAP$REPLY_CHECK$STORAGE_CHECK"'
var area="'"$AREA"'";
var pb=require("palmbus"),h=createHandle(pb);
var acknowledged=false;
function unclear(reason){
  console.log("[?] "+reason);
  process.exit(2);
}
h.call("luna://com.webos.service.lowlevelstorage/setData",
  JSON.stringify({dbgroups:[{dbid:"factory",items:{contiArea2All:area}}]}))
.on("response",function(m){
  if(acknowledged)return;
  var raw,r;
  try{raw=m.payload();r=uniqueReply(raw);}catch(e){return unclear("Invalid write reply");}
  if(r && r.returnValue===false){
    console.log("[-] Failed: "+raw);
    return process.exit(1);
  }
  if(!r || r.returnValue!==true)return unclear("Missing write confirmation");
  acknowledged=true;
  console.log("[+] NVRAM contiArea2All set to "+area);
  setTimeout(function(){
    h.call("luna://com.webos.service.lowlevelstorage/getData",
      JSON.stringify({dbgroups:[{dbid:"factory",items:["contiArea2All"]}]}))
    .on("response",function(reply){
      try{
        var payload=reply.payload();
        var value=storageValue(payload);
        if(value!==area && value!==Number(area))
          return unclear("Read-back failed or value differs");
        console.log("[+] Verify: "+payload);
        process.exit(0);
      }catch(e){return unclear("Invalid read-back reply");}
    });
  },1000);
});
setTimeout(function(){
  unclear(acknowledged ? "Read-back timeout" : "Write confirmation timeout");
},7000);'
}

# Responses can arrive in either order. Only count the first reply per service.
SECONDARY_CHECK='
var replies={};
function secondaryReply(name){
  return function(m){
    if(Object.prototype.hasOwnProperty.call(replies,name))return;
    var raw="invalid reply", ok=false;
    try{raw=m.payload();ok=uniqueReply(raw).returnValue===true;}catch(e){}
    replies[name]=ok;
    console.log((ok?"[+] ":"[!] ")+name+": "+raw);
    if(typeof replies.configd==="boolean" && typeof replies.settings==="boolean")
      process.exit(replies.configd && replies.settings ? 0 : 3);
  };
}
'

# Update configd overrides and settings DB to match US region. (VERIFIED)
# configd overrides persist through reboot.
# Settings DB stores user-facing values like country name.
set_configd_us() {
    node -e "$NODE_BOOTSTRAP$REPLY_CHECK$SECONDARY_CHECK"'
var pb=require("palmbus"),h=createHandle(pb);
h.call("luna://com.webos.service.config/setConfigs",
  JSON.stringify({configs:{"tv.model.languageCountrySel":"US","tv.model.hwSettingGroup":"US","tv.model.continentIndx":10}}))
.on("response",secondaryReply("configd"));
setTimeout(function(){
  h.call("luna://com.webos.service.settings/setSystemSettings",
    JSON.stringify({category:"option",settings:{country:"USA",smartServiceCountryCode3:"USA",localeCountryGroup:"langSelUS"}}))
  .on("response",secondaryReply("settings"));
},500);
setTimeout(function(){console.log("[!] Secondary reply timeout");process.exit(3);},5000);'
}

# Update configd overrides and settings DB for any area code. (UNVERIFIED for non-US)
# Decodes the area code to get languageCountry/hwSettingGroup names,
# then sets configd (persists through reboot) and settings DB.
# NOTE: Only US (22282) has been fully tested. Country/langGroup mappings
# for other regions are best-effort based on firmware analysis.
set_configd() {
    AREA="$1"
    node -e "$NODE_BOOTSTRAP$REPLY_CHECK$SECONDARY_CHECK"'
var area=parseInt("'"$AREA"'");
var LC=["NORDIC","NON NORDIC","EAST EU","WEST EU","ETC EU","AJ","JA","IL","TW","CO","PA","CN","HK","KR","US","CA","MX","HN","BR","CL","PE","AR","EC","JP","EU","IR","PH","BW","CS"];
var HW=["EU","AJ JA IL","TW CO","CN HK","KR","US","SA","JP"];
var COUNTRY={US:"USA",CA:"CAN",MX:"MEX",BR:"BRA",AR:"ARG",CL:"CHL",PE:"PER",CO:"COL",EC:"ECU",HN:"HND",PA:"PAN",CN:"CHN",HK:"HKG",TW:"TWN",KR:"KOR",JP:"JPN",PH:"PHL",IL:"ISR",EU:"DEU",AJ:"AUS",JA:"ZAF",CS:"RUS"};
var LANGGRP={US:"langSelUS",CA:"langSelUS",MX:"langSelUS",BR:"langSelBR",CN:"langSelCN",HK:"langSelHK",TW:"langSelTW",KR:"langSelKR",JP:"langSelJP",EU:"langSelEU"};
var ci=area&0x7F, lc=(area>>7)&0x1F, hw=(area>>12)&0xF;
var lcName=LC[lc]||"US", hwName=HW[hw]||"US";
var cc=COUNTRY[lcName]||lcName;
var lg=LANGGRP[lcName]||"langSel"+lcName;
console.log("[+] Decoded: ci="+ci+" lang="+lcName+" hw="+hwName+" country="+cc);
var pb=require("palmbus"),h=createHandle(pb);
h.call("luna://com.webos.service.config/setConfigs",
  JSON.stringify({configs:{"tv.model.languageCountrySel":lcName,"tv.model.hwSettingGroup":hwName,"tv.model.continentIndx":ci}}))
.on("response",secondaryReply("configd"));
setTimeout(function(){
  h.call("luna://com.webos.service.settings/setSystemSettings",
    JSON.stringify({category:"option",settings:{country:cc,smartServiceCountryCode3:cc,localeCountryGroup:lg}}))
  .on("response",secondaryReply("settings"));
},500);
setTimeout(function(){console.log("[!] Secondary reply timeout");process.exit(3);},5000);'
}

# Reboot via luna service. The response is reported ("[+]"/"[-]", same
# convention as write_area()) but the command still exits 0 unconditionally
# after a short wait: the TV dropping the SSH link mid-reboot is the normal,
# expected outcome of a successful call, not a failure.
reboot_tv() {
    echo "Rebooting TV..."
    node -e "$NODE_BOOTSTRAP$REPLY_CHECK"'
var pb=require("palmbus"),h=createHandle(pb);
h.call("luna://com.webos.service.sleep/shutdown/machineReboot",JSON.stringify({"reason":"remoteKey"}))
.on("response",function(m){
  var r=null;
  try{r=uniqueReply(m.payload());}catch(e){}
  if(r && r.returnValue===true){console.log("[+] Reboot accepted.");}
  else if(r && r.returnValue===false){console.log("[-] Reboot failed: "+m.payload());}
  else{console.log("[?] Reboot reply unclear.");}
});
setTimeout(function(){process.exit(0);},3000);'
}

# Require a positive response from every verification service.
verify() {
    node -e "$NODE_BOOTSTRAP$REPLY_CHECK"'
var pb=require("palmbus"),h=createHandle(pb);
var pending={NVRAM:true,factorymanager:true,configd:true,settings:true},failed=false;
function check(label,uri,body){
  h.call(uri,JSON.stringify(body)).on("response",function(m){
    if(!pending[label])return;
    delete pending[label];
    var raw=m.payload(),reply;
    console.log(label+": "+raw);
    try{reply=uniqueReply(raw);}catch(e){reply=null;}
    if(!reply || reply.returnValue!==true)failed=true;
    if(Object.keys(pending).length===0)process.exit(failed?1:0);
  });
}
check("NVRAM","luna://com.webos.service.lowlevelstorage/getData",
  {dbgroups:[{dbid:"factory",items:["contiArea2All"]}]});
setTimeout(function(){
  check("factorymanager","luna://com.webos.service.factorymanager/getFactoryOpt",
    {keys:["contiArea2All"],subscribe:false});
},500);
setTimeout(function(){
  check("configd","luna://com.webos.service.config/getConfigs",
    {configNames:["tv.model.languageCountrySel","tv.model.hwSettingGroup","tv.model.continentIndx"]});
},1000);
setTimeout(function(){
  check("settings","luna://com.webos.service.settings/getSystemSettings",
    {category:"option",keys:["country","smartServiceCountryCode3","localeCountryGroup"]});
},1500);
setTimeout(function(){process.exit(1);},5000);'
}

# --- Main ---
case "$1" in
    read)
        read_area
        ;;
    verify)
        verify
        ;;
    reboot)
        reboot_tv
        ;;
    "")
        echo "Usage: $0 <area_code|read|verify|reboot>"
        echo ""
        echo "Examples:"
        echo "  $0 read          Read current area option"
        echo "  $0 verify        Verify all region settings"
        echo "  $0 22282         Set area option to US (22282)"
        echo "  $0 reboot        Reboot the TV"
        echo ""
        echo "Common area codes:"
        echo "  22282 = US  (continentIdx=10, lang=US, hw=US)"
        echo "  19461 = EU/KR (continentIdx=5, lang=EU, hw=KR)"
        exit 1
        ;;
    *)
        echo "Setting area option to $1..."
        write_area "$1"
        write_status=$?
        echo ""
        case "$write_status" in
            0) ;;
            2)
                echo "[?] Write or read-back unconfirmed. Secondary settings skipped."
                exit 2
                ;;
            *)
                echo "[!] Write step stopped (status $write_status). Secondary settings skipped."
                # Reserve 3 exclusively for the secondary stage.
                if [ "$write_status" -eq 3 ]; then exit 2; fi
                exit "$write_status"
                ;;
        esac
        if [ "$1" = "22282" ]; then
            echo "Setting configd and settings to US (verified)..."
            set_configd_us
        else
            echo "Setting configd and settings (best-effort mapping)..."
            set_configd "$1"
        fi
        cfg_status=$?
        if [ "$cfg_status" -ne 0 ]; then
            echo "[!] Secondary settings unconfirmed (status $cfg_status)."
            exit 3
        fi
        echo ""
        echo "Done. Run '$0 reboot' or use the remote to reboot."
        echo "After reboot, check Settings on the TV in case it asks you to confirm a country."
        ;;
esac
