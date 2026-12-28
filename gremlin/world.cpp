// CPU voxel renderer. World coordinates use Y up, Z forward. Flat-shaded
// box faces are projected to scanlines with a per-pixel depth buffer.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <vector>
#include <string>
using namespace std;
constexpr int W=1080,H=1920;
constexpr float focal=964;
struct RGB { unsigned char r,g,b; };
RGB pixels[H][W], sky[H][W];
float depth[H][W];
struct Color {
    float r,g,b;
    Color(int c=0):r(c>>16),g((c>>8)&255),b(c&255){}
    Color(float x,float y,float z):r(x),g(y),b(z){}
    Color operator*(float n)const{return {r*n,g*n,b*n};}
    Color operator+(Color c)const{return {r+c.r,g+c.g,b+c.b};}
    RGB rgb()const{return {(unsigned char)clamp(r,0.f,255.f),
                          (unsigned char)clamp(g,0.f,255.f),
                          (unsigned char)clamp(b,0.f,255.f)};}
};
struct Palette {Color zenith,mist,rock,top,leaf,trim,base;};
Palette palettes[]={
    {0x3796ee,0xffedc9,0x37556c,0x78db74,0x169c69,0xffbc58,0x16acbb},
    {0x9f96ee,0xffefd9,0x625582,0xffb2ce,0xfd83b0,0xffce8c,0x9771be},
    {0x2875c8,0xe5fcff,0x466599,0xe4fcff,0x43c6d6,0xff9c47,0x54aee0},
    {0x521459,0xff9962,0x3c3354,0x9b7086,0xcf4554,0xffac32,0xff5019},
    {0x219ada,0xffebbe,0xa94b38,0xffc068,0x699362,0x6aede2,0xe57939},
    {0x2879d8,0xfceefa,0x626aa0,0x5fdec6,0x8878de,0xffd15a,0xabdcff}
};
Palette p;
uint32_t seed;
float noise(int x,int z){
    uint32_t a=uint32_t(x)*239987u+uint32_t(z)*93373u+seed;
    a=(a^(a>>16))*0x7feb352du;
    a=(a^(a>>15))*0x846ca68bu;
    return float(a^(a>>16))/4294967296.f;
}
float eyeX,eyeY,eyeZ,horizon,center;
float sx(float x,float z){return center+(x-eyeX)*focal/z;}
float sy(float y,float z){return horizon+(eyeY-y)*focal/z;}
int cut(float x,int limit){return int(clamp(ceilf(x-.5f),0.f,float(limit)));}
RGB shade(Color c,float z){
    float fog=clamp((z-3)*.018f,0.f,1.f);
    return (c*(1-fog)+p.mist*fog).rgb();
}
void span(int y,int a,int b,float z,RGB c){
    for(int x=a;x<b;x++) if(z<depth[y][x]){
        pixels[y][x]=c; depth[y][x]=z;
    }
}
// Project front, horizontal and side faces, clipping at the near plane.
void box(float x,float y,float z,float w,float h,float d,Color c){
    float a=z-eyeZ,b=a+d;
    if(b<.08f || a>57) return;
    float l=x-eyeX,r=l+w;
    if(l*focal>(W-center)*b || r*focal<-center*b) return;
    if(a>.08f){
        int x0=cut(sx(x,a),W), x1=cut(sx(x+w,a),W);
        int y0=cut(sy(y+h,a),H),y1=cut(sy(y,a),H);
        RGB col=shade(c*.78f,a);
        for(int i=y0;i<y1;i++)span(i,x0,x1,a,col);
    }
    a=max(a,.08f);
    if(eyeY>y+h || eyeY<y){
        float height=eyeY>y+h?y+h:y;
        float u=sy(height,a),v=sy(height,b);
        Color surface=c*(eyeY>y+h?1.03f:.50f);
        for(int i=cut(min(u,v),H);i<cut(max(u,v),H);i++){
            float t=(eyeY-height)*focal/(i+.5f-horizon);
            span(i,cut(sx(x,t),W),cut(sx(x+w,t),W),t,shade(surface,t));
        }
    }
    if(l>0 || r<0){
        float dx=l>0?l:r;
        float u=center+dx*focal/a,v=center+dx*focal/b;
        for(int i=cut(min(u,v),W);i<cut(max(u,v),W);i++){
            float t=dx*focal/(i+.5f-center);
            int y0=cut(sy(y+h,t),H),y1=cut(sy(y,t),H);
            RGB col=shade(c*(l>0?.92f:.58f),t);
            for(int j=y0;j<y1;j++) if(t<depth[j][i]){
                depth[j][i]=t; pixels[j][i]=col;
            }
        }
    }
}
float path(int k){return 1.85f*sinf(k*.97f+noise(0,0)*6)+.5f*sinf(k*.6f);}
float level(int k){return .65f*sinf(k*.86f);}
void island(int k){
    float x=path(k),y=level(k),z=k*6;
    bool bridge=(k%6==3);
    box(x-1.45f,y-1.2f,z-1.4f,2.9f,1,2.8f,p.rock);
    box(x-1,y-2,z-1,2,.85f,2,p.rock*.8f);
    box(x-1.5f,y-.32f,z-1.5f,3,.12f,3,p.trim);
    for(int i=0;i<6;i++) for(int j=0;j<6;j++)
        box(x-1.5f+.5f*i,y-.2f,z-1.5f+.5f*j,.5f,.2f,.5f,
            p.top*(.88f+.15f*noise(k*36+i,j)));
    if(bridge)for(int i=0;i<10;i++){
        float t=(i+.5f)/10;
        box(x+(path(k+1)-x)*t-.77f,y+(level(k+1)-y)*t-.16f,
            z+1.5f+i*.3f,1.54f,.15f,.27f,i%2?0xb97855:0xcf9062);
    }
    if(k%2==0){
        float a=x+(k%4?-1.25f:1.25f);
        box(a-.08f,y,z-.78f,.16f,1.12f,.16f,0x694143);
        box(a-.21f,y+1,z-.91f,.42f,.5f,.42f,0x9a5142);
        box(a-.225f,y+1.07f,z-.925f,.45f,.34f,.45f,0xffde71);
        box(a-.27f,y+1.5f,z-.97f,.54f,.1f,.54f,0x503652);
        // Stepped shadow cast from the lantern across the tiles.
        for(int i=0;i<6;i++)
            box(a-.1f-i*.068f,y,z-.76f+i*.155f,.2f,.004f,.158f,p.top*.61f);
        box(a-.64f,y,z+.14f,.42f,.005f,.4f,p.top*.61f);
    }
}
void frame(int n,int biome){
    float step=n/33.f;
    int k=int(step);
    float f=step-k;
    float jump=clamp((f-.18f)/.64f,0.f,1.f);
    float blend=f*f*(3-2*f);
    eyeZ=6*step;
    eyeX=path(k)+(path(k+1)-path(k))*blend;
    eyeY=1.62f+level(k)+(level(k+1)-level(k))*blend+4.4f*jump*(1-jump);
    center=W*.5f-65*(path(k+1)-path(k))*6*f*(1-f);
    horizon=H*.325f+24*cosf(step*6.283185f);
    for(int i=0;i<H;i++){
        fill_n(depth[i],W,100.f);
        copy_n(sky[i],W,pixels[i]);
    }
    for(int j=k;j<=k+10;j++) island(j);
    for(int j=int(eyeZ/3)-1;j<int(eyeZ/3)+20;j++){
        for(int side:{-1,1})for(int layer=0;layer<3;layer++){
            int s=side*(layer+1);
            float x=side*(6+layer*5+floorf(noise(s,j)*4)),z=j*3;
            float y=floorf(noise(s+19,j)*(layer?11:6))-4+3*layer;
            if(biome==5 && noise(s,j)<.48f)continue;
            float base=biome==5?y-3:-13;
            box(x-1.48f,base,z,2.96f,y-base,2.96f,p.rock*(.7f+.48f*noise(s+7,j)));
            box(x-1.5f,y,z,3,.45f,3,p.top);
            if(noise(s+32,j)>.58f){
                box(x-.25f,y+.45f,z+1,.5f,2.3f,.5f,0x73485a);
                for(int m=0;m<3;m++){
                    float w=1.35f-.33f*m;
                    box(x-w,y+2+m*.7f,z+1.25f-w,w*2,.8f,w*2,p.leaf*(.82f+.1f*m));
                }
                box(x-1.35f,y+.45f,z+1,1.8f,.01f,1.8f,p.top*.68f);
            }
        }
        for(int i=-4;i<=4;i++)
            box(i*3-1.5f,-13,j*3,3,1,3,p.base*(.8f+.25f*noise(i,j)));
    }
}
// Panel stream: first frame index, Y, height, then packed opaque RGB.
int main(int argc,char **argv){
    if(argc!=5)return 1;
    seed=strtoul(argv[1],nullptr,10);
    int biome=atoi(argv[2]),count=atoi(argv[3]);
    if(biome<0 || biome>=6)return 2;
    p=palettes[biome];
    for(int y=0;y<H;y++)for(int x=0;x<W;x++){
        float t=min(y/640.f,1.f);
        float d=hypotf(x-769.f,y-268.f);
        sky[y][x]=(p.zenith*(1-t)+p.mist*t+Color(0xffdfb0)*(d<66?1.f:.35f*expf(-d/130))).rgb();
    }
    FILE *panels=fopen(argv[4],"rb");
    if(!panels)return 3;
    int next,y=0,h=0;
    vector<RGB> panel;
    if(fscanf(panels,"%d",&next)!=1 || next!=0)return 4;
    for(int i=0;i<count;i++){
        if(i==next){
            if(fscanf(panels," %d %d",&y,&h)!=2 || fgetc(panels)!='\n' ||
               y<0 || h<1 || y+h>=1400)return 5;
            panel.resize(886*h);
            if(fread(panel.data(),3,panel.size(),panels)!=panel.size())return 6;
            if(fscanf(panels,"%d",&next)!=1)next=-1;
        }
        frame(i,biome);
        for(int j=0;j<h;j++)copy_n(panel.data()+886*j,886,pixels[y+j]+97);
        if(fwrite(pixels,3,W*H,stdout)!=W*H)return 7;
    }
}
