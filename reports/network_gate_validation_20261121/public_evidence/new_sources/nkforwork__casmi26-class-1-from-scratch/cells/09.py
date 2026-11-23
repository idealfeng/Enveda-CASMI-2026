%%writefile experiments/ranking/fragments.cpp
// Scores for fixed candidate spectra. Input weights are square roots of normalized intensities.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <vector>

using Index = std::int64_t;
struct Pair { double dot; Index q, r; };

static void entropy_weights(const double *w, Index n, std::vector<double>& p) {
    double entropy = 0, total = 0;
    for (Index i = 0; i < n; ++i) {
        double x = w[i]*w[i];
        if (x > 0) entropy -= x * std::log(x);
    }
    double power = entropy < 3 ? 0.25 + 0.25*entropy : 1.;
    p.resize(n);
    for (Index i = 0; i < n; ++i) {
        p[i] = std::pow(w[i]*w[i], power);
        total += p[i];
    }
    if (total > 0) for (double &v : p) v /= total;
}

static void collect(std::vector<Pair>& pairs, const double *qm, const double *qw, Index nq,
                    const double *rm, const double *rw, Index nr, double shift) {
    Index lower = 0;
    for (Index i = 0; i < nq; ++i) {
        while (lower < nr && rm[lower]+shift < qm[i]-.015) ++lower;
        for (Index j = lower; j < nr && rm[j]+shift <= qm[i]+.015; ++j)
            pairs.push_back({qw[i]*rw[j], i, j});
    }
}
static bool stronger(const Pair& a, const Pair& b) {
    if (a.dot != b.dot) return a.dot > b.dot;
    if (a.q != b.q) return a.q < b.q;
    return a.r < b.r;
}

extern "C" void fixed_features(const double *qm, const double *qw, Index nq, double qp,
        const double *rm, const double *rw, const Index *offsets, const Index *rows,
        const Index *cand, Index nr, Index nc, const double *precursors, double *out) {
    std::vector<double> qe, re, idf(nq);
    std::vector<std::uint32_t> frequency(nq,0);
    std::vector<Pair> pairs;
    std::vector<char> used_q(nq), used_r;
    entropy_weights(qw, nq, qe);
    // Each library identity may vote once per query peak, regardless of replicate count.
    for (Index k = 0; k < nr; ++k) {
        Index a=offsets[rows[k]], b=offsets[rows[k]+1], lower=a;
        double maximum=0;
        for (Index j=a; j<b; ++j) maximum=std::max(maximum, rw[j]);
        for (Index i=0; i<nq; ++i) {
            while (lower<b && rm[lower]<qm[i]-.015) ++lower;
            for (Index j=lower; j<b && rm[j]<=qm[i]+.015; ++j)
                if (rw[j] >= .1*maximum) { frequency[i] |= (1u << cand[k]); break; }
        }
    }
    double qfrag=0, qidf=0, qphysical=0;
    for (Index i=0; i<nq; ++i) {
        idf[i] = 1.+std::log((nc+1.)/ (1.+__builtin_popcount(frequency[i])));
        if (qm[i] < qp-1.5) {
            qfrag += qw[i]*qw[i]; qidf += qw[i]*qw[i]*idf[i];
            qphysical += std::pow(qw[i],4)*qm[i];
        }
    }
    for (Index k=0; k<nr; ++k) {
        Index row=rows[k], a=offsets[row], n=offsets[row+1]-a;
        const double *m=rm+a, *w=rw+a;
        entropy_weights(w, n, re);
        pairs.clear();
        collect(pairs, qm,qw,nq,m,w,n,0.);
        std::sort(pairs.begin(),pairs.end(),stronger);
        std::fill(used_q.begin(),used_q.end(),false); used_r.assign(n,false);
        double rphysical=0, physical=0;
        double ent=0, precise=0, frag=0, rf=0, rare=0, qexp=0, rexp=0, product=0, strong=0;
        for (Index j=0; j<n; ++j) if(m[j]<precursors[row]-1.5) {
            rf += w[j]*w[j]; rphysical += std::pow(w[j],4)*m[j];
        }
        for(const Pair& p: pairs) {
            if(used_q[p.q] || used_r[p.r]) continue;
            used_q[p.q]=used_r[p.r]=true;
            double x=qe[p.q], y=re[p.r];
            ent += x*std::log1p(y/x)+y*std::log1p(x/y);
            double d=(qm[p.q]-m[p.r])/std::max(.002, qm[p.q]*15.e-6);
            precise += p.dot*std::exp(-.5*d*d);
            qexp += qw[p.q]*qw[p.q]; rexp += w[p.r]*w[p.r];
            product += p.dot;
            if(qm[p.q]<qp-1.5 && m[p.r]<precursors[row]-1.5) {
                if (std::abs(qm[p.q]-m[p.r]) <= .01) physical += p.dot*p.dot*std::sqrt(qm[p.q]*m[p.r]);
                frag += p.dot; rare += qw[p.q]*qw[p.q]*idf[p.q];
                if(qw[p.q]*qw[p.q]>.005 && w[p.r]*w[p.r]>.005) ++strong;
            }
        }
        double shifted=product;
        double delta=qp-precursors[row];
        if(std::abs(delta)>.03 && std::abs(delta)<60) {
            collect(pairs,qm,qw,nq,m,w,n,delta);
            std::sort(pairs.begin(),pairs.end(),stronger);
            std::fill(used_q.begin(),used_q.end(),false); used_r.assign(n,false);
            shifted=0;
            for(const Pair& p:pairs) if(!used_q[p.q] && !used_r[p.r]) {
                used_q[p.q]=used_r[p.r]=true; shifted+=p.dot;
            }
        }
        double *s=out+k*9;
        s[0]=std::min(1.,ent/1.3862943611198906);
        s[1]=qfrag>1.e-5 && rf>1.e-5 ? std::min(1.,frag/std::sqrt(qfrag*rf)):0.;
        s[2]=qidf>1.e-5 ? std::min(1.,rare/qidf) : 0.;
        s[3]=precise; s[4]=shifted;
        s[5]=std::sqrt(qexp*rexp);
        s[6]=std::log1p(strong);
        s[7]=frag;
        s[8]=qphysical>1.e-15 && rphysical>1.e-15 ? std::min(1.,physical/std::sqrt(qphysical*rphysical)):0.;
    }
}
