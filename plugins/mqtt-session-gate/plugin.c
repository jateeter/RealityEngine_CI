/* Mosquitto v5 plugin API; built against the pinned upstream headers, not a copied ABI. */
#include <mosquitto.h>
#include <mosquitto/broker_plugin.h>
#include <openssl/x509.h>
#include <openssl/evp.h>
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#include "session_gate.h"
struct adapter {mosquitto_plugin_id_t *identifier;session_gate *gate;};
static int authenticate(int event,void *data,void *userdata){
 (void)event;struct adapter*a=userdata;struct mosquitto_evt_basic_auth*ed=data;
 X509*cert=mosquitto_client_certificate(ed->client);char cn[SG_NAME]={0},pin[65]={0};int ok=0;
 if(cert){
  X509_NAME*subject=X509_get_subject_name(cert);int i=X509_NAME_get_index_by_NID(subject,NID_commonName,-1);
  if(i>=0&&X509_NAME_get_index_by_NID(subject,NID_commonName,i)<0){
   ASN1_STRING*value=X509_NAME_ENTRY_get_data(X509_NAME_get_entry(subject,i));int n=ASN1_STRING_length(value);
   if(n>0&&n<SG_NAME){memcpy(cn,ASN1_STRING_get0_data(value),(size_t)n);ok=(int)strlen(cn)==n&&sg_identifier(cn);}
  }
  unsigned char digest[EVP_MAX_MD_SIZE];unsigned n=0;
  if(!X509_digest(cert,EVP_sha256(),digest,&n)||n!=32)ok=0;
  else for(unsigned i=0;i<32;i++)snprintf(pin+2*i,3,"%02x",digest[i]);
  X509_free(cert); /* The Mosquitto API returns an owned certificate reference. */
 }
 const char*id=mosquitto_client_id(ed->client);
 if(!ok||!ed->username||strcmp(cn,ed->username)||sg_admit(a->gate,cn,pin,id,(uintptr_t)ed->client)){
  mosquitto_log_printf(MOSQ_LOG_NOTICE,"EI_SESSION_AUTH_DENIED cn=%s client=%s",sg_identifier(cn)?cn:"INVALID",sg_identifier(id)?id:"INVALID");
  return MOSQ_ERR_AUTH;
 }
 mosquitto_log_printf(MOSQ_LOG_NOTICE,"EI_SESSION_AUTH_ADMITTED cn=%s client=%s",cn,id);
 return MOSQ_ERR_SUCCESS;
}
static int disconnected(int event,void*data,void*userdata){
 (void)event;struct adapter*a=userdata;struct mosquitto_evt_disconnect*ed=data;
 int clean=ed->reason==MOSQ_ERR_SUCCESS;int r=sg_release(a->gate,(uintptr_t)ed->client,clean);
 if(!r)mosquitto_log_printf(MOSQ_LOG_NOTICE,"EI_SESSION_RETIRED disposition=%s",clean?"CLEAN":"UNRESOLVED");
 return MOSQ_ERR_SUCCESS;
}
static int authorize(int event,void*data,void*userdata){
 (void)event;struct adapter*a=userdata;struct mosquitto_evt_acl_check*ed=data;
 if(!ed->client)return MOSQ_ERR_PLUGIN_DEFER;
 return sg_active(a->gate,(uintptr_t)ed->client)?MOSQ_ERR_ACL_DENIED:MOSQ_ERR_PLUGIN_DEFER;
}
static int tick(int event,void*data,void*userdata){
 (void)event;(void)data;struct adapter*a=userdata;char id[SG_NAME];
 while(sg_expire(a->gate,id)){
  mosquitto_log_printf(MOSQ_LOG_NOTICE,"EI_SESSION_EXPIRED client=%s",id);
  mosquitto_kick_client_by_clientid(id,false);
 }
 return MOSQ_ERR_SUCCESS;
}
MOSQUITTO_PLUGIN_DECLARE_VERSION(5)
int mosquitto_plugin_init(mosquitto_plugin_id_t*identifier,void**userdata,struct mosquitto_opt*options,int count){
 const char*policy=NULL,*journal=NULL;
 for(int i=0;i<count;i++){
  if(!strcmp(options[i].key,"policy")&&!policy)policy=options[i].value;
  else if(!strcmp(options[i].key,"journal")&&!journal)journal=options[i].value;
  else return MOSQ_ERR_INVAL;
 }
 if(!policy||!journal)return MOSQ_ERR_INVAL;
 struct adapter*a=calloc(1,sizeof(*a));if(!a)return MOSQ_ERR_NOMEM;
 a->identifier=identifier;a->gate=sg_open(policy,journal);if(!a->gate){free(a);return MOSQ_ERR_AUTH;}
 if(mosquitto_callback_register(identifier,MOSQ_EVT_BASIC_AUTH,authenticate,NULL,a)||mosquitto_callback_register(identifier,MOSQ_EVT_DISCONNECT,disconnected,NULL,a)||mosquitto_callback_register(identifier,MOSQ_EVT_ACL_CHECK,authorize,NULL,a)||mosquitto_callback_register(identifier,MOSQ_EVT_TICK,tick,NULL,a)){
  mosquitto_callback_unregister(identifier,MOSQ_EVT_BASIC_AUTH,authenticate,NULL);mosquitto_callback_unregister(identifier,MOSQ_EVT_DISCONNECT,disconnected,NULL);mosquitto_callback_unregister(identifier,MOSQ_EVT_ACL_CHECK,authorize,NULL);mosquitto_callback_unregister(identifier,MOSQ_EVT_TICK,tick,NULL);sg_close(a->gate);free(a);return MOSQ_ERR_INVAL;
 }
 *userdata=a;return MOSQ_ERR_SUCCESS;
}
int mosquitto_plugin_cleanup(void*userdata,struct mosquitto_opt*options,int count){
 (void)options;(void)count;struct adapter*a=userdata;if(!a)return MOSQ_ERR_SUCCESS;
 mosquitto_callback_unregister(a->identifier,MOSQ_EVT_BASIC_AUTH,authenticate,NULL);mosquitto_callback_unregister(a->identifier,MOSQ_EVT_DISCONNECT,disconnected,NULL);
 mosquitto_callback_unregister(a->identifier,MOSQ_EVT_ACL_CHECK,authorize,NULL);mosquitto_callback_unregister(a->identifier,MOSQ_EVT_TICK,tick,NULL);
 sg_close(a->gate);free(a);return MOSQ_ERR_SUCCESS;
}
