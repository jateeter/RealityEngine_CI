#ifdef __APPLE__
#define _DARWIN_C_SOURCE 1
#endif
#define _DEFAULT_SOURCE 1
#define _POSIX_C_SOURCE 200809L
#include "session_gate.h"
#include <fcntl.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <unistd.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <pthread.h>
#include <limits.h>
#include <time.h>
#ifdef SG_TEST_CLOCK
extern time_t sg_test_now(void);
#define NOW() sg_test_now()
#else
#define NOW() time(NULL)
#endif
#define MAX_FILE 1048576
#define MAX_HISTORY 4096
struct row {char cn[SG_NAME],id[SG_NAME],pin[65],op[SG_NAME];unsigned gen,prev,used;int data_allowed;uintptr_t token;};
struct session_gate {struct row rows[SG_MAX];size_t count;int fd,poisoned;pthread_mutex_t mutex;time_t opened,expires;};
int sg_identifier(const char *s){
 if(!s||!*s||strlen(s)>=SG_NAME)return 0;
 for(;*s;s++)if(!((*s>='a'&&*s<='z')||(*s>='A'&&*s<='Z')||(*s>='0'&&*s<='9')||*s=='_'||*s=='-'||*s=='.'))return 0;
 return 1;
}
static int pin_ok(const char*s){if(!s||strlen(s)!=64)return 0;for(;*s;s++)if(!((*s>='0'&&*s<='9')||(*s>='a'&&*s<='f')))return 0;return 1;}
static int private_fd(const char *path,int flags){
 int fd=open(path,flags|O_NOFOLLOW,0600);struct stat s;
 if(fd<0)return -1;
 if(fstat(fd,&s)||!S_ISREG(s.st_mode)||s.st_uid!=getuid()||s.st_nlink!=1||(s.st_mode&077)||s.st_size>MAX_FILE){close(fd);return -1;}
 return fd;
}
static int number(const char*s,unsigned*out){
 char *end;unsigned long v;if(!s||!*s||*s<'0'||*s>'9')return -1;
 errno=0;v=strtoul(s,&end,10);if(errno||*end||v>1000000UL||(*s=='0'&&s[1]))return -1;*out=(unsigned)v;return 0;
}
static int split(char *s,char **fields,size_t want){
 size_t n=0;char *start=s;
 if(!strchr(s,'\n'))return -1;
 for(char*p=s;;p++){if(*p=='\t'||*p=='\n'){char c=*p;*p=0;if(n>=want)return -1;fields[n++]=start;start=p+1;if(c=='\n'){if(*start)return -1;break;}}else if(!*p)return -1;}
 return n==want?0:-1;
}
static int durable_line(session_gate*g,const char*line){
 struct stat st;size_t size=strlen(line),done=0;
 if(fstat(g->fd,&st)||st.st_size+(off_t)size>MAX_FILE){g->poisoned=1;return -1;}
 while(done<size){ssize_t n=write(g->fd,line+done,size-done);if(n<0&&errno==EINTR)continue;if(n<=0){g->poisoned=1;return -1;}done+=(size_t)n;}
 if(fsync(g->fd)){g->poisoned=1;return -1;}return 0;
}
static int event(session_gate*g,struct row*r,const char*kind){
 char line[768];int n=snprintf(line,sizeof(line),"%s\t%s\t%s\t%u\t%s\t%s\n",r->cn,r->id,r->pin,r->gen,r->op,kind);
 if(n<0||(size_t)n>=sizeof(line))return -1;
 return durable_line(g,line);
}
session_gate *sg_open(const char *policy,const char *journal){
 if(!policy||!journal||policy[0]!='/'||journal[0]!='/')return NULL;
 int pfd=private_fd(policy,O_RDONLY);if(pfd<0)return NULL;
 session_gate*g=calloc(1,sizeof(*g));if(!g){close(pfd);return NULL;}g->fd=-1;
 if(pthread_mutex_init(&g->mutex,NULL)){close(pfd);free(g);return NULL;}
 FILE*p=fdopen(pfd,"r");if(!p){close(pfd);sg_close(g);return NULL;}
 char line[768],scope[SG_NAME],*f[7];int bad=0;
 if(!fgets(line,sizeof(line),p)||split(line,f,3)||strcmp(f[0],"EI_MQTT_SESSION_POLICY_V1")||!sg_identifier(f[1]))bad=1;
 if(!bad){
  char*end;errno=0;unsigned long long expiry=strtoull(f[2],&end,10);g->opened=NOW();
  if(errno||*end||*f[2]<'1'||*f[2]>'9'||g->opened<=0||expiry<=(unsigned long long)g->opened||expiry>(unsigned long long)g->opened+86400ULL)bad=1;
  else{g->expires=(time_t)expiry;strcpy(scope,f[1]);}
 }
 while(!bad&&fgets(line,sizeof(line),p)){
  if(g->count>=SG_MAX||split(line,f,7)){bad=1;break;}struct row*r=&g->rows[g->count];
  if(!sg_identifier(f[0])||!sg_identifier(f[1])||!pin_ok(f[2])||number(f[3],&r->gen)||number(f[4],&r->prev)||!r->gen||r->gen!=r->prev+1||!sg_identifier(f[5])||(strcmp(f[6],"primary")&&strcmp(f[6],"negative"))){bad=1;break;}
  for(size_t i=0;i<g->count;i++)if(!strcmp(g->rows[i].id,f[1])||!strcmp(g->rows[i].op,f[5]))bad=1;
  if(bad)break;
  r->data_allowed=!strcmp(f[6],"primary");strcpy(r->cn,f[0]);strcpy(r->id,f[1]);strcpy(r->pin,f[2]);strcpy(r->op,f[5]);g->count++;
 }
 if(ferror(p))bad=1;
 fclose(p);if(bad||!g->count){sg_close(g);return NULL;}
 /* The private state directory must pre-exist; initialization fsyncs it as well. */
 char parent[PATH_MAX];if(strlen(journal)>=sizeof(parent)){sg_close(g);return NULL;}strcpy(parent,journal);char *slash=strrchr(parent,'/');
 if(!slash||slash==parent){sg_close(g);return NULL;}*slash=0;
 int dir=open(parent,O_RDONLY|O_NOFOLLOW);struct stat ds;
 if(dir<0){sg_close(g);return NULL;}
 if(fstat(dir,&ds)||!S_ISDIR(ds.st_mode)||ds.st_uid!=getuid()||(ds.st_mode&077)){close(dir);sg_close(g);return NULL;}
 g->fd=private_fd(journal,O_CREAT|O_RDWR|O_APPEND);
 if(g->fd<0||flock(g->fd,LOCK_EX|LOCK_NB)){close(dir);sg_close(g);return NULL;}
 FILE*j=fdopen(dup(g->fd),"r");if(!j){close(dir);sg_close(g);return NULL;}
 if(!fgets(line,sizeof(line),j)){
  snprintf(line,sizeof(line),"EI_MQTT_SESSION_JOURNAL_V1\t%s\n",scope);
  if(durable_line(g,line)||fsync(dir))bad=1;
 }else if(split(line,f,2)||strcmp(f[0],"EI_MQTT_SESSION_JOURNAL_V1")||strcmp(f[1],scope))bad=1;
 struct history {char id[SG_NAME],cn[SG_NAME],op[SG_NAME],pin[65];unsigned gen;int closed;} *history=calloc(MAX_HISTORY,sizeof(*history));size_t count=0;
 if(!history)bad=1;
 while(!bad&&fgets(line,sizeof(line),j)){
  unsigned generation;
  if(split(line,f,6)||!sg_identifier(f[0])||!sg_identifier(f[1])||!pin_ok(f[2])||number(f[3],&generation)||!generation||!sg_identifier(f[4])){bad=1;break;}
  if(!strcmp(f[5],"ADMIT")){
   if(count==MAX_HISTORY){bad=1;break;}
   unsigned previous=0;
   for(size_t h=0;h<count;h++){
    if(!strcmp(history[h].op,f[4]))bad=1;
    if(!strcmp(history[h].id,f[1])){if(strcmp(history[h].cn,f[0]))bad=1;previous=history[h].gen;}
   }
   if(bad||generation!=previous+1){bad=1;break;}
   struct history*h=&history[count++];strcpy(h->cn,f[0]);strcpy(h->id,f[1]);strcpy(h->pin,f[2]);strcpy(h->op,f[4]);h->gen=generation;
  }else if(!strcmp(f[5],"CLEAN")||!strcmp(f[5],"ABORT")){
   struct history*h=NULL;
   for(size_t k=0;k<count;k++)if(!strcmp(history[k].id,f[1]))h=&history[k];
   if(!h||h->closed||h->gen!=generation||strcmp(h->cn,f[0])||strcmp(h->op,f[4])||strcmp(h->pin,f[2]))bad=1;else h->closed=1;
  }else bad=1;
 }
 if(ferror(j))bad=1;
 for(size_t i=0;!bad&&i<g->count;i++){
  struct row*r=&g->rows[i];
  for(size_t h=0;h<count;h++){
   if(!strcmp(history[h].id,r->id)){if(strcmp(history[h].cn,r->cn))bad=1;r->used=history[h].gen;}
   if(!strcmp(history[h].op,r->op)&&strcmp(history[h].id,r->id))bad=1;
   if(!strcmp(history[h].op,r->op)&&history[h].gen!=r->gen)bad=1;
  }
  if(r->used>r->gen||(r->used<r->gen&&r->prev!=r->used))bad=1;
 }
 free(history);fclose(j);close(dir);
 if(bad){sg_close(g);return NULL;}return g;
}
int sg_admit(session_gate*g,const char*cn,const char*pin,const char*id,uintptr_t token){
 if(!g||NOW()<g->opened||NOW()>=g->expires||!sg_identifier(cn)||!sg_identifier(id)||!pin_ok(pin)||!token)return -1;
 pthread_mutex_lock(&g->mutex);int result=-1;
 for(size_t i=0;!g->poisoned&&i<g->count;i++){
  struct row*r=&g->rows[i];if(strcmp(r->cn,cn)||strcmp(r->pin,pin)||strcmp(r->id,id))continue;
  if(r->token||r->used>=r->gen||r->prev!=r->used)break;
  for(size_t k=0;k<g->count;k++)if(g->rows[k].token==token){pthread_mutex_unlock(&g->mutex);return -1;}
  if(!event(g,r,"ADMIT")){r->token=token;r->used=r->gen;result=0;}break;
 }
 pthread_mutex_unlock(&g->mutex);return result;
}
int sg_release(session_gate*g,uintptr_t token,int clean){
 if(!g||!token){
  return -1;
 }
 pthread_mutex_lock(&g->mutex);
 int result=-1;
 for(size_t i=0;i<g->count;i++)if(g->rows[i].token==token){
  if(!g->poisoned&&!event(g,&g->rows[i],clean?"CLEAN":"ABORT")){g->rows[i].token=0;result=0;}break;
 }
 pthread_mutex_unlock(&g->mutex);return result;
}
int sg_active(session_gate*g,uintptr_t token){
 if(!g||!token||NOW()<g->opened||NOW()>=g->expires)return -1;
 pthread_mutex_lock(&g->mutex);int r=-1;
 if(!g->poisoned)for(size_t i=0;i<g->count;i++)if(g->rows[i].token==token&&g->rows[i].data_allowed)r=0;
 pthread_mutex_unlock(&g->mutex);return r;
}
int sg_expire(session_gate*g,char id[SG_NAME]){
 if(!g||(NOW()>=g->opened&&NOW()<g->expires))return 0;
 pthread_mutex_lock(&g->mutex);int r=0;
 for(size_t i=0;i<g->count;i++)if(g->rows[i].token){
  event(g,&g->rows[i],"ABORT");strcpy(id,g->rows[i].id);g->rows[i].token=0;r=1;break;
 }
 pthread_mutex_unlock(&g->mutex);return r;
}
void sg_close(session_gate*g){if(!g)return;if(g->fd>=0)close(g->fd);pthread_mutex_destroy(&g->mutex);free(g);}
